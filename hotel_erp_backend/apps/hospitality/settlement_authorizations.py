"""Approved event receivables, meal credits and internal consumption limits."""
from decimal import Decimal
from uuid import UUID
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from apps.hospitality.models import POSSettlementAuthorization, PropertyGuest, POSMembership
from apps.hospitality.services import require_property
from apps.inventory.models import StoreLocation

SPECIAL_METHODS = ("event_charge", "house_use", "meal_plan", "complimentary")
INTERNAL_METHODS = ("house_use", "complimentary")
ACCOUNT_KINDS = {"event_charge":"asset", "meal_plan":"liability", "house_use":"expense", "complimentary":"expense"}


def customer_eligible(branch_id, customer):
    return customer and customer.is_active and (
        PropertyGuest.objects.filter(branch_id=branch_id,customer=customer).exists()
        or POSMembership.objects.filter(branch_id=branch_id,customer=customer,is_active=True).exists())


def ledger_balance(rows):
    sums = rows.aggregate(credit=Sum("credit"), debit=Sum("debit"))
    return (sums["credit"] or Decimal("0"))-(sums["debit"] or Decimal("0"))


def validate_authorization(row):
    if row.method not in SPECIAL_METHODS or row.outlet.branch_id != row.branch_id or not row.outlet.is_active:
        raise ValidationError("Authorization must belong to an active property outlet.")
    if row.account.branch_id != row.branch_id or not row.account.is_active or row.account.is_cash or row.account.kind != ACCOUNT_KINDS[row.method]:
        raise ValidationError("Select an active property account of the required type.")
    if row.customer_id and not customer_eligible(row.branch_id,row.customer):
        raise ValidationError("Customer must be active and registered at this property.")
    if row.method in ("event_charge","meal_plan") and not row.customer_id:
        raise ValidationError("Event and meal plan require a registered customer.")
    if row.method == "meal_plan":
        journal=row.funding_journal
        if not journal or journal.branch_id!=row.branch_id or journal.status!="posted" or journal.is_opening:
            raise ValidationError("A posted property funding journal is required.")
        if ledger_balance(journal.lines.filter(account=row.account))<row.limit:
            raise ValidationError("Funding journal does not cover the approved meal credit.")
        if ledger_balance(journal.lines.filter(account__is_cash=True))>=0:
            raise ValidationError("Funding journal must evidence a cash-funded liability.")
    elif row.funding_journal_id:
        raise ValidationError("Funding journal is only for meal plans.")
    if row.limit<=0 or row.ends_on<row.starts_on:
        raise ValidationError("Positive limit and valid dates required.")


@transaction.atomic
def prepare_authorization(user, branch_id, **data):
    require_property(user,branch_id)
    if not user.groups.filter(name="Financial Manager").exists():
        raise PermissionDenied("Financial Manager preparation required.")
    Branch.objects.select_for_update().get(pk=branch_id)
    outlet=StoreLocation.objects.filter(pk=data.pop("outlet"),branch_id=branch_id,is_active=True).first()
    account=LedgerAccount.objects.filter(branch_id=branch_id,code=data.pop("account_code"),is_active=True).first()
    if not outlet or not account:
        raise ValidationError("Valid property outlet and ledger account required.")
    if data.get("funding_journal_id") and POSSettlementAuthorization.objects.filter(funding_journal_id=data["funding_journal_id"]).exists():
        raise ValidationError("Funding journal is already reserved for a meal authorization.")
    row=POSSettlementAuthorization(branch_id=branch_id,outlet=outlet,account=account,prepared_by=user,**data)
    from apps.customers.models import Customer
    if row.customer_id and not Customer.objects.filter(pk=row.customer_id).exists():
        raise ValidationError("Customer is unavailable.")
    if row.funding_journal_id and not LedgerJournal.objects.filter(pk=row.funding_journal_id,branch_id=branch_id).exists():
        raise ValidationError("Funding journal is unavailable.")
    validate_authorization(row)
    row.save(force_insert=True)
    return row


@transaction.atomic
def review_authorization(user, branch_id, row_id, action):
    require_property(user,branch_id)
    if not user.groups.filter(name="General Manager").exists():
        raise PermissionDenied("General Manager approval required.")
    Branch.objects.select_for_update().get(pk=branch_id)
    row=POSSettlementAuthorization.objects.select_for_update().filter(pk=row_id,branch_id=branch_id).first()
    if not row:
        raise NotFound("Authorization not found in this property.")
    if action=="approve" and row.status=="draft" and row.prepared_by_id!=user.pk:
        validate_authorization(row)
        row.status="approved";row.approved_by=user;row.approved_at=timezone.now()
        row.save(update_fields=("status","approved_by","approved_at"))
    elif action=="close" and row.status=="approved":
        row.status="closed";row.save(update_fields=("status",))
    else:
        raise ValidationError("Invalid authorization transition or reviewer.")
    return row


def authorization_payload(row):
    used=row.charges.aggregate(total=Sum("gross"))["total"] or Decimal("0.00")
    return {"id":str(row.pk),"method":row.method,"label":row.label,"outlet":row.outlet.name,
        "outlet_id":str(row.outlet_id),"customer":str(row.customer_id or ""),
        "account":row.account.code,"limit":format(row.limit,".2f"),"used_menu_value":format(used,".2f"),
        "remaining":format(row.limit-used,".2f"),"starts_on":row.starts_on.isoformat(),
        "ends_on":row.ends_on.isoformat(),"status":row.status,"evidence":row.evidence}


def resolve_authorization(check, cfg, method, target_id, gross, reason):
    from apps.hospitality.account_charges import account_config
    config=account_config(cfg,method)
    if not config:
        raise ValidationError("This settlement method is disabled.")
    try:
        target_id=UUID(str(target_id))
    except (ValueError,TypeError):
        raise ValidationError("Select a valid approved authorization.")
    today=timezone.localdate()
    row=POSSettlementAuthorization.objects.select_for_update().filter(pk=target_id,
        branch_id=check.branch_id,outlet_id=check.outlet_id,method=method,status="approved",
        starts_on__lte=today,ends_on__gte=today,approved_by__isnull=False).first()
    if not row or row.prepared_by_id==row.approved_by_id:
        raise ValidationError("An independently approved active authorization is required.")
    validate_authorization(row)
    if check.membership_id and row.customer_id != check.membership.customer_id:
        raise ValidationError("Authorization does not match the bill customer.")
    if method in ("event_charge","meal_plan") and not row.customer_id:
        raise ValidationError("Customer authorization required.")
    if method in INTERNAL_METHODS:
        if config.get("cost_only_zero_output_tax_approved") is not True:
            raise ValidationError("Finance must approve the cost-only zero-output-tax policy.")
        if not isinstance(reason,str) or not 8<=len(reason.strip())<=250:
            raise ValidationError("Record an 8–250 character internal consumption reason.")
    if method=="meal_plan":
        if config.get("zero_tax_redemption_approved") is not True:
            raise ValidationError("Finance must approve the zero-tax redemption policy.")
        # Include draft/approved debit commitments as reservations; only posted
        # credits fund redemptions. One funding journal cannot fund two plans.
        lines=LedgerLine.objects.filter(account=row.account,journal__branch_id=check.branch_id)
        posted=ledger_balance(lines.filter(journal__status="posted"))
        reserved=lines.exclude(journal__status="posted").aggregate(total=Sum("debit"))["total"] or Decimal("0")
        if gross>posted-reserved:
            raise ValidationError("Insufficient posted prepaid liability after pending commitments.")
    used=row.charges.aggregate(total=Sum("gross"))["total"] or Decimal("0")
    if used+gross>row.limit:
        raise ValidationError("Approved authorization limit exceeded.")
    return row
