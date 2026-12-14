"""Atomic cash pilot. No electronic payment, EFRIS invoice, or automatic GL approval."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from apps.finance.ledger_validation import validate_lines
from apps.finance.models import CashFlow, PaymentMethod
from apps.hospitality.cash_config import cash_config
from apps.hospitality.extra_charges import validate_fee_for_settlement
from apps.hospitality.models import CashierSession, POSCashReceipt, POSAccountCharge, POSCheck, POSElectronicReceipt, POSElectronicEvidence
from apps.hospitality.account_charges import resolve_target
from apps.hospitality.settlement_authorizations import SPECIAL_METHODS, INTERNAL_METHODS, resolve_authorization
from apps.hospitality.services import require_outlet, require_property
from apps.hospitality.settlement_preflight import bill_fingerprint, money_amount, validate_tender
from apps.inventory.models import InventoryBalance, StockLedger
from apps.inventory.sale_batches import lock_ordinary_sale_batches, consume_ordinary_sale_batches
from apps.materials_control.models import FiscalPeriod, POSImportBatch
from apps.materials_control.recipe_costing import expand_recipe_demand
from core.constants.choices import CashFlowType, LedgerReferenceType

CENT = Decimal("0.01")
QTY = Decimal("0.0001")
ZERO = Decimal("0.00")


def inclusive_tax(gross, rate):
    try:
        rate = Decimal(str(rate))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Invalid configured recipe tax rate.")
    if not rate.is_finite() or rate < 0 or rate > 100:
        raise ValidationError("Invalid configured recipe tax rate.")
    return (gross * rate / (100 + rate)).quantize(CENT, rounding=ROUND_HALF_UP)


def cashier_for_check(user, check):
    employee = require_property(user, check.branch_id)
    if not user.groups.filter(name="Cashier").exists() or not user.has_perm("hospitality.change_poscheck"):
        raise PermissionDenied("Only an assigned cashier can settle a check.")
    require_outlet(employee, check.outlet)
    return employee


def receipt_payload(receipt):
    from apps.hospitality.cash_reversal import enabled, payload as reversal_payload
    from apps.hospitality.item_returns import receipt_returns
    reversal=getattr(receipt,"reversal",None)
    return {
        "receipt_number": receipt.receipt_number, "check": str(receipt.pos_check_id),
        "business_date": receipt.business_date.isoformat(), "currency": "UGX",
        "gross": str(receipt.gross), "net": str(receipt.net), "tax": str(receipt.tax),
        "tendered": str(receipt.tendered), "change": str(receipt.change),
        "extra_charge": receipt.pos_check.extra_charge,
        "pax":receipt.pos_check.pax,"footer_note":receipt.pos_check.footer_snapshot,
        "journal_status": receipt.journal.status,
        "status": "refunded" if reversal and reversal.status=="paid" else "cash_recorded",
        "reversal_enabled": enabled(receipt.pos_check),
        "reversal": reversal_payload(reversal) if reversal else None,
        **receipt_returns(receipt),
        "notice": "Internal cash receipt, not a fiscal tax invoice.",
    }


@transaction.atomic
def settle_cash(user, check, *, amount, fingerprint, validate_only=False, method="cash", target_id=None, reason="", evidence_id=None, cash_amount=None, cash_confirmed=False):
    employee = cashier_for_check(user, check)
    Branch.objects.select_for_update().get(pk=check.branch_id)
    check = POSCheck.objects.select_for_update().get(pk=check.pk)
    cashier_for_check(user, check)
    if method not in ("cash", "credit_sale", "room_charge", "electronic", *SPECIAL_METHODS):
        raise ValidationError("Unsupported settlement method.")
    electronic = method == "electronic"
    noncash = method not in ("cash","electronic")
    mixed_cash=money_amount(cash_amount) if electronic and cash_amount is not None else ZERO
    if electronic and mixed_cash>0 and cash_confirmed is not True:raise ValidationError("Confirm actual exact cash received.")
    prior_electronic=POSElectronicReceipt.objects.filter(pos_check=check).select_related("evidence","session","journal").first()
    if prior_electronic:
        if not electronic or validate_only or str(prior_electronic.evidence_id)!=str(evidence_id) or prior_electronic.session.cashier_id!=employee.pk or prior_electronic.evidence.fingerprint!=fingerprint or prior_electronic.cash_amount!=mixed_cash:
            raise ValidationError("Check already settled electronically.")
        return prior_electronic,False
    internal = method in INTERNAL_METHODS
    authorization = None
    tendered = money_amount(amount) if method=="cash" else ZERO
    prior_charge = POSAccountCharge.objects.filter(pos_check=check).select_related("session", "journal").first()
    if prior_charge:
        if (validate_only or prior_charge.session.cashier_id != employee.pk or prior_charge.fingerprint != fingerprint
                or prior_charge.method != method or str(prior_charge.authorization_id or prior_charge.folio_id or prior_charge.customer_id) != str(target_id)
                or prior_charge.reason != (reason.strip() if isinstance(reason,str) else "")):
            raise ValidationError("Check already charged; do not collect another payment.")
        return prior_charge, False
    prior = POSCashReceipt.objects.filter(pos_check=check).select_related("session", "journal").first()
    if prior:
        if validate_only:
            raise ValidationError("Check already settled.")
        if noncash or electronic or prior.session.cashier_id != employee.pk or prior.fingerprint != fingerprint or prior.tendered != tendered:
            raise ValidationError("Check already settled; do not collect another payment.")
        return prior, False
    cfg = cash_config(check.outlet_id)
    if not cfg:
        raise ValidationError("Cash settlement is not enabled for this outlet.")
    if check.status != POSCheck.STATUS_OPEN:
        raise ValidationError("Only open checks can be settled.")
    from apps.hospitality.electronic_evidence import require_unheld
    evidence=None
    if electronic:
        from apps.hospitality.electronic_evidence import settlement_enabled,mixed_enabled
        from apps.finance.operational_mapping import approved_accounts
        if not evidence_id:raise ValidationError("Select matched electronic evidence.")
        from rest_framework import serializers
        evidence_id=serializers.UUIDField().run_validation(evidence_id)
        evidence=POSElectronicEvidence.objects.select_for_update().filter(pk=evidence_id,pos_check=check,status="matched",session__cashier=employee).first()
        if not evidence or not evidence.reviewed_by_id or evidence.reviewed_by_id==user.pk or evidence.fingerprint!=fingerprint or evidence.business_date!=timezone.localdate() or not settlement_enabled(check.outlet_id,evidence.channel):
            raise ValidationError("Independently matched same-day evidence and enabled channel required.")
        attempt=getattr(evidence,"provider_attempt",None)
        if attempt and (attempt.status!="successful" or attempt.financial_reference!=evidence.reference):raise ValidationError("Verified provider payment required.")
        if mixed_cash!=evidence.planned_cash_amount or (mixed_cash and not mixed_enabled(check.outlet_id,evidence.channel)):
            raise ValidationError("Exact approved cash remainder and mixed tender opt-in required.")
        if check.order_lines.filter(kitchen_cancellations__status="pending").exists():
            raise ValidationError("Resolve pending kitchen cancellations.")
        mapping=approved_accounts(check.branch_id,"pos_"+evidence.channel,check.outlet_id)
        if not mapping:raise ValidationError("Approved electronic clearing account required.")
        clearing_code=mapping["clearing"]
    else:
        require_unheld(check)
    if method!="credit_sale":
        from apps.hospitality.deposits import require_no_unapplied_deposit
        require_no_unapplied_deposit(check)
    if check.reservation_id:
        if method != "room_charge":
            raise ValidationError("Use the matching room folio for this check.")
        if not check.room_service_delivered_at:
            raise ValidationError("Confirm room service delivery before charging the guest folio.")
    session = CashierSession.objects.select_for_update().filter(
        branch_id=check.branch_id, outlet_id=check.outlet_id, cashier=employee,
        status=CashierSession.STATUS_OPEN,
    ).first()
    if not session:
        raise ValidationError("Open your own till for this outlet first.")
    if electronic and session.pk!=evidence.session_id:raise ValidationError("Original evidence till must remain open.")
    lines = list(check.order_lines.select_for_update().order_by("pk"))
    snapshot = [dict(id=x.pk, quantity=x.quantity, unit_price_snapshot=x.unit_price_snapshot,
                     line_total=x.line_total, voided_at=x.voided_at) for x in lines]
    if fingerprint != bill_fingerprint(check, snapshot):
        raise ValidationError("Bill changed; review it again before settlement.")
    active = [x for x in lines if not x.voided_at]
    if not active:
        raise ValidationError("At least one active menu item is required.")
    fee=validate_fee_for_settlement(check)
    fee_amount=Decimal(fee.get("amount","0.00"))
    fee_tax=Decimal(fee.get("tax","0.00"))
    fee_net=fee_amount-fee_tax
    if fee and method in (*INTERNAL_METHODS,"meal_plan"):
        raise ValidationError("Remove extra charges before internal consumption or meal plan settlement.")
    gross = sum((x.line_total for x in active), ZERO)+fee_amount
    if method in (*INTERNAL_METHODS,"meal_plan") and any(x.discount_amount>0 for x in active):
        raise ValidationError("Discounted checks are not eligible for internal consumption or meal plan redemption.")
    if noncash:
        validate_tender("cash", gross, gross)
        if method in SPECIAL_METHODS:
            authorization=resolve_authorization(check,cfg,method,target_id,gross,reason)
            customer,folio,receivable_code=authorization.customer,None,authorization.account.code
        else:
            customer, folio, receivable_code = resolve_target(check, cfg, method, target_id, gross)
        change = ZERO
    elif electronic:
        tendered,change,_=validate_tender("mixed" if mixed_cash else "electronic",gross,evidence.amount,evidence.reference)
        if tendered+mixed_cash!=gross:raise ValidationError("Cash and electronic funds must exactly cover the bill.")
    else:
        tendered, change, _ = validate_tender("cash", gross, tendered)
    today = timezone.localdate()
    from apps.hospitality.day_close import require_open_day
    require_open_day(check.outlet_id, today)
    if timezone.localdate(session.opened_at) != today:
        raise ValidationError("Close the earlier business-date till and open today's till.")
    if POSImportBatch.objects.filter(outlet_id=check.outlet_id, business_date=today).exists():
        raise ValidationError("External POS imports exist for this outlet and date; reconcile before settling.")
    periods = list(FiscalPeriod.objects.select_for_update().filter(
        branch_id=check.branch_id, start_date__lte=today, end_date__gte=today))
    if len(periods) != 1 or periods[0].status != FiscalPeriod.STATUS_OPEN:
        raise ValidationError("Exactly one open fiscal period is required.")
    if LedgerJournal.objects.filter(branch_id=check.branch_id, is_opening=True,
        status="posted", business_date__lt=today).count() != 1:
        raise ValidationError("Verified opening balance required.")
    if cfg.get("tax_inclusive") is not True or not isinstance(cfg.get("recipe_tax_rates"), dict):
        raise ValidationError("Finance must explicitly configure tax-inclusive pricing and every recipe tax rate.")
    rates = cfg["recipe_tax_rates"]
    tax = fee_tax
    line_taxes={}
    demand = defaultdict(lambda: Decimal("0.0000"))
    for line in active:
        if line.recipe.outlet_id != check.outlet_id or line.line_total <= 0:
            raise ValidationError("Invalid order line.")
        if str(line.recipe_id) not in rates:
            raise ValidationError("A menu item has no approved tax rate.")
        line_taxes[line.pk]=inclusive_tax(line.line_total, rates[str(line.recipe_id)])
        tax += line_taxes[line.pk]
        try:
            expanded = expand_recipe_demand(line.recipe, line.quantity, require_published=True)
        except DjangoValidationError as exc:
            raise ValidationError("A recipe is not eligible for stock posting.") from exc
        if not expanded:
            raise ValidationError("A menu item has no stock ingredients.")
        for item_id, qty in expanded.items():
            demand[item_id] += qty
    if (internal or method=="meal_plan") and tax!=ZERO:
        raise ValidationError("This pilot only supports explicitly approved zero-tax internal or prepaid redemptions.")
    net = gross - tax
    demand = {key: qty.quantize(QTY) for key, qty in demand.items()}
    balances = {row.item_id: row for row in InventoryBalance.objects.select_for_update().filter(
        store_id=check.outlet_id, item_id__in=demand).order_by("item_id")}
    # GRNs also create anonymous receipt layers for ordinary untracked goods.
    # Named lots and expiry-tracked goods remain blocked pending FEFO support.
    costs = {}
    for item_id, qty in demand.items():
        bal = balances.get(item_id)
        if not bal or qty <= 0 or qty > bal.available_quantity or bal.weighted_average_cost <= 0:
            raise ValidationError("Insufficient or unvalued ingredient stock.")
        if not bal.item.is_active or bal.item.batch_tracking or bal.item.expiry_tracking:
            raise ValidationError("Inactive or batch-tracked ingredient requires separate review.")
        costs[item_id] = (qty * bal.weighted_average_cost).quantize(QTY)
    try:
        batches = lock_ordinary_sale_batches(check.outlet_id, demand, balances)
    except DjangoValidationError as exc:
        raise ValidationError(exc.messages) from exc
    cogs = sum(costs.values(), ZERO).quantize(CENT, rounding=ROUND_HALF_UP)
    expected = {"cash": ("asset", True), "revenue": ("revenue", False),
                "tax": ("liability", False), "inventory": ("asset", False), "cogs": ("expense", False)}
    account_codes = cfg.get("accounts")
    if noncash and isinstance(account_codes, dict):
        account_codes = {**account_codes, "receivable": receivable_code}
        expected.pop("cash")
        expected["receivable"] = ("liability" if method=="meal_plan" else "expense" if internal else "asset", False)
        if internal:
            # Expense at stock cost, no revenue or tax posting.
            expected = {"receivable":("expense",False),"inventory":("asset",False)}
    if electronic and isinstance(account_codes,dict):
        if not mixed_cash:expected.pop("cash")
        expected["clearing"]=("asset",False)
        account_codes={**account_codes,"clearing":clearing_code}
    if not isinstance(account_codes, dict) or any(not isinstance(account_codes.get(k), str) for k in expected):
        raise ValidationError("Finance must configure all five ledger accounts.")
    if len({account_codes[k] for k in expected}) != len(expected):
        raise ValidationError("Finance ledger accounts must be distinct.")
    accounts = {}
    for key, (kind, is_cash) in expected.items():
        account = LedgerAccount.objects.select_for_update().filter(
            branch_id=check.branch_id, code=account_codes[key], is_active=True,
            kind=kind, is_cash=is_cash).first()
        if not account:
            raise ValidationError("An approved property ledger account is missing or invalid.")
        accounts[key] = account
    # PaymentMethod is global master data. Pilot requires an explicitly chosen
    # active cash method and does not create or guess payment methods.
    if method=="cash" or mixed_cash:
        cash_name = cfg.get("cash_payment_method")
        if not isinstance(cash_name, str) or not cash_name.strip():
            raise ValidationError("Configure the cash payment method.")
        payment_method = PaymentMethod.objects.filter(name=cash_name, is_active=True).first()
        if not payment_method:
            raise ValidationError("Configured cash payment method is unavailable.")
    activity = "operating" if method=="cash" or mixed_cash else ""
    if internal:
        if cogs<=ZERO:
            raise ValidationError("Internal consumption requires positive valued ingredient cost.")
        rows=[(accounts["receivable"],cogs,ZERO),(accounts["inventory"],ZERO,cogs)]
    else:
        rows = [(accounts["clearing" if electronic else "receivable" if noncash else "cash"], gross-mixed_cash, ZERO)]
        if mixed_cash:rows.append((accounts["cash"],mixed_cash,ZERO))
        if fee and fee["revenue_account"]!=accounts["revenue"].code:
            fee_account=LedgerAccount.objects.select_for_update().filter(branch_id=check.branch_id,code=fee["revenue_account"],is_active=True,kind="revenue",is_cash=False).first()
            if not fee_account:
                raise ValidationError("Extra-charge revenue account is no longer available.")
            rows.extend([(accounts["revenue"], ZERO, net-fee_net),(fee_account,ZERO,fee_net)])
        else:
            rows.append((accounts["revenue"], ZERO, net))
        if tax:
            rows.append((accounts["tax"], ZERO, tax))
        if cogs:
            rows.extend([(accounts["cogs"], cogs, ZERO), (accounts["inventory"], ZERO, cogs)])
    try:
        validate_lines([(a.kind, a.is_cash, d, c) for a,d,c in rows], cash_activity=activity)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    receipt_number = ("POS-ELEC-" if electronic else "POS-ACCT-" if noncash else "POS-CASH-") + check.pk.hex.upper()
    source_key = ("native-pos-electronic:" if electronic else "native-pos-account:" if noncash else "native-pos-cash:") + str(check.pk)
    if LedgerJournal.objects.filter(branch_id=check.branch_id, source_key=source_key).exists():
        raise ValidationError("Existing POS journal requires Finance reconciliation.")
    if validate_only:
        return {
            "check": str(check.pk), "method": method, "currency": "UGX",
            "target": str(target_id) if noncash else "",
            "bill_total": format(gross, ".2f"), "tendered": format(tendered, ".2f"),
            "change": format(change, ".2f"), "reference": "",
            "cashier_session": str(session.pk), "bill_fingerprint": fingerprint,
            "status": "preflight_only", "settlement_enabled": True,
            "blockers": [],
            "notice": "Account charge validated; no funds will be recorded." if noncash else "Cash pilot checks passed. Confirm actual cash received before recording. Final posting revalidates all controls.",
        }
    journal = LedgerJournal.objects.create(branch_id=check.branch_id, period=periods[0],
        source_key=source_key, business_date=today, evidence="Internal POS evidence " + receipt_number,
        cash_activity=activity, prepared_by=user)
    LedgerLine.objects.bulk_create([LedgerLine(journal=journal, account=a, debit=d, credit=c) for a,d,c in rows])
    if electronic:
        mixed_flow=None
        if mixed_cash:
            mixed_flow=CashFlow.objects.create(store_id=check.outlet_id,amount=mixed_cash,transaction_type=CashFlowType.INFLOW,
                reference=receipt_number,payment_method=payment_method,note="Exact cash portion of verified mixed POS settlement.",created_by=user)
        receipt=POSElectronicReceipt.objects.create(pos_check=check,evidence=evidence,session=session,journal=journal,
            clearing_account=accounts["clearing"],cash_amount=mixed_cash,cash_account=accounts.get("cash") if mixed_cash else None,cashflow=mixed_flow,receipt_number=receipt_number,business_date=today,gross=gross,net=net,tax=tax,cogs=cogs)
        evidence.status="settled";evidence.save(update_fields=["status"])
    elif noncash:
        receipt = POSAccountCharge.objects.create(pos_check=check, session=session, journal=journal,
            method=method, customer=customer, folio=folio, authorization=authorization,
            reason=reason.strip() if isinstance(reason,str) else "", reference=receipt_number,
            fingerprint=fingerprint, business_date=today, gross=gross, net=net, tax=tax, cogs=cogs)
    else:
        flow = CashFlow.objects.create(store_id=check.outlet_id, amount=gross,
            transaction_type=CashFlowType.INFLOW, reference=receipt_number, payment_method=payment_method,
            note="Native POS cash receipt; journal awaits independent approval.", created_by=user)
        receipt = POSCashReceipt.objects.create(pos_check=check, session=session, journal=journal, cashflow=flow,
            receipt_number=receipt_number, fingerprint=fingerprint, business_date=today,
            gross=gross, net=net, tax=tax, tendered=tendered, change=change, cogs=cogs)
    if method=="cash":
        from .models import POSCashLineSnapshot
        POSCashLineSnapshot.objects.bulk_create([POSCashLineSnapshot(receipt=receipt,line=line,name=line.item_name_snapshot,quantity=line.quantity,gross=line.line_total,tax=line_taxes[line.pk]) for line in active])
    for item_id, qty in demand.items():
        bal = balances[item_id]
        consume_ordinary_sale_batches(batches[item_id], qty)
        bal.quantity_in_stock -= qty
        bal.save(update_fields=("quantity_in_stock", "updated_at"))
        StockLedger.objects.create(item_id=item_id, store_id=check.outlet_id, business_date=today,
            quantity_out=qty, reference_type=LedgerReferenceType.POS_DEPLETION,
            reference_id=receipt.pk, unit_cost_snapshot=bal.weighted_average_cost,
            total_cost_snapshot=costs[item_id], wac_before=bal.weighted_average_cost,
            wac_after=bal.weighted_average_cost, note="Native POS receipt " + receipt_number, created_by=user)
    check.status = POSCheck.STATUS_SETTLED
    check.save(update_fields=("status", "updated_at"))
    return receipt, True
