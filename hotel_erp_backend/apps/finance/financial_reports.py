"""Restricted ledger workspace. No operational posting or invented opening balances."""
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.permissions import BasePermission
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.views import APIView
from rest_framework.response import Response
from .ledger_models import LedgerAccount, LedgerJournal
from .ledger_service import REPORT_ROLES, _scope, create_account, prepare_journal, approve_journal, post_journal, posted_statements
from .statement_engine import KINDS, ACTIVITIES
from .asset_models import CATEGORY_CHOICES
from .asset_service import register_asset, prepare_depreciation, asset_report
from .reconciliation_service import prepare_reconciliation, confirm_reconciliation, reconciliation_register


class FinancialAccess(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        employee = getattr(u, 'employee_profile', None)
        return bool(u.is_authenticated and u.is_active and employee and employee.is_active
                    and employee.branch_id and u.groups.filter(name__in=REPORT_ROLES).exists())


class AccountInput(serializers.Serializer):
    code = serializers.CharField(max_length=50)
    name = serializers.CharField(max_length=150)
    kind = serializers.ChoiceField(choices=sorted(KINDS))
    report_group = serializers.CharField(max_length=100)
    is_cash = serializers.BooleanField(default=False)


class LineInput(serializers.Serializer):
    account = serializers.CharField(max_length=50)
    debit = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal('0.00'), default=Decimal('0.00'))
    credit = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal('0.00'), default=Decimal('0.00'))


class JournalInput(serializers.Serializer):
    source_key = serializers.CharField(max_length=150)
    business_date = serializers.DateField()
    evidence = serializers.CharField(max_length=4000)
    lines = LineInput(many=True, min_length=2, max_length=200)
    is_opening = serializers.BooleanField(default=False)
    cash_activity = serializers.ChoiceField(choices=sorted(ACTIVITIES), allow_blank=True, default='')


class DateInput(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()


def checked(call, **kwargs):
    try:
        return call(**kwargs)
    except DjangoValidationError as exc:
        raise ValidationError(exc.messages) from exc


def row(label, amount, group=''):
    return {'label': label, 'amount': str(amount), 'group': group}


def groups(items):
    return [row(label, value, kind) for (kind, label), value in sorted(items.items())]


def report_rows(result):
    pl, bs, cf = (result[k] for k in ('profit_and_loss', 'balance_sheet', 'cash_flow_direct'))
    indirect = result['cash_flow_indirect']
    indirect_rows = [row('Net profit / loss', indirect['net_profit'], 'Operating activities'),
        row('Remove investing / financing profit or loss', indirect['nonoperating_profit_adjustment'], 'Operating adjustments')]
    indirect_rows += [row(f'{code} — {name} ({group})', amount, 'Noncash balance movements')
                      for (kind,group,code,name),amount in sorted(indirect['account_adjustments'].items()) if amount]
    indirect_rows += [row(label, indirect[key], section) for key,label,section in (
        ('operating','Net cash from operating activities','Operating activities'),
        ('investing','Net cash from investing activities','Investing activities'),
        ('financing','Net cash from financing activities','Financing activities'),
        ('net_movement','Net change in cash','Cash reconciliation'),('opening_cash','Opening cash','Cash reconciliation'),
        ('closing_cash','Closing cash','Cash reconciliation'),('difference','Difference from direct operating cash','Validation'),
        ('cash_reconciliation_difference','Cash reconciliation difference','Validation'))]
    return {
        'cash_flow_indirect': indirect_rows,
        'profit_and_loss': groups(pl['groups']) + [row('Net profit / loss', pl['net_profit'])],
        'balance_sheet': groups(bs['groups']) + [
            row('Prior unclosed earnings', bs['prior_unclosed_earnings'], 'equity'),
            row('Period profit / loss', bs['period_profit'], 'equity'),
            row('Total assets', bs['assets']), row('Total liabilities', bs['liabilities']),
            row('Total equity', bs['equity']), row('Unreconciled difference', bs['difference'])],
        'cash_flow': [row(k.replace('_', ' ').title(), v) for k, v in cf.items()],
        'trial_balance': [{'label': k, 'debit': str(v['debit']), 'credit': str(v['credit'])}
                          for k, v in sorted(result['trial_balance'].items())],
        'notices': [{'label': 'Provisional: posted internal journals only. Operational sources and opening balances must be reconciled. Indirect cash flow bridges profit through actual noncash account movements; review working-capital and noncash classifications before final presentation.'}],
    }


class FinancialBase(APIView):
    permission_classes = [FinancialAccess]

    def scope(self, request):
        branch = request.user.employee_profile.branch_id
        supplied = request.query_params.get('branch')
        if supplied and supplied != str(branch):
            raise PermissionDenied('Financial reports are restricted to your property.')
        _scope(request.user, branch)
        return {'actor': request.user, 'branch_id': branch}


class FinancialStatements(FinancialBase):
    def get(self, request):
        scope = self.scope(request)
        data = DateInput(data=request.query_params)
        data.is_valid(raise_exception=True)
        result = checked(posted_statements, **scope, **data.validated_data)
        return Response(report_rows(result))


class FinancialPOSReports(FinancialBase):
    """Finance-visible operational POS evidence, deliberately not a revenue ledger.

    POS settlement and source-to-GL posting are not part of this endpoint.  It
    reports the current order and KOT evidence so Finance can reconcile it to
    independently posted cash, receivables and revenue entries.
    """

    REPORT_TYPES = {"summary", "detailed", "kot"}

    def get(self, request):
        scope = self.scope(request)
        dates = DateInput(data=request.query_params)
        dates.is_valid(raise_exception=True)
        report_type = request.query_params.get("type", "summary")
        if report_type not in self.REPORT_TYPES:
            raise ValidationError({"type": "Choose summary, detailed or kot."})

        from apps.hospitality.models import KitchenOrderTicket, POSCheck, POSOrderLine

        start, end, branch_id = dates.validated_data["start"], dates.validated_data["end"], scope["branch_id"]
        checks = POSCheck.objects.filter(
            branch_id=branch_id, created_at__date__range=(start, end),
        ).select_related("outlet", "table", "membership__customer")

        if report_type == "detailed":
            rows = POSOrderLine.objects.filter(pos_check__in=checks).select_related(
                "pos_check__outlet", "pos_check__table", "pos_check__membership__customer", "kitchen_ticket",
            ).order_by("created_at")
            return Response([{
                "order_time": line.created_at.isoformat(),
                "check": line.pos_check.reference,
                "outlet": line.pos_check.outlet.name,
                "table": line.pos_check.table.code if line.pos_check.table_id else line.pos_check.table_reference or "Walk-in",
                "member": line.pos_check.membership.membership_number if line.pos_check.membership_id else "",
                "item": line.item_name_snapshot,
                "quantity": str(line.quantity),
                "unit_price": str(line.unit_price_snapshot),
                "line_total": str(line.line_total),
                "kitchen_ticket": line.kitchen_ticket.ticket_number if line.kitchen_ticket_id else "Not sent",
                "kot_status": line.kitchen_ticket.status if line.kitchen_ticket_id else "",
                "line_status": "voided" if line.voided_at else "active",
                "kitchen_note": line.order_note,
            } for line in rows])

        if report_type == "kot":
            tickets = KitchenOrderTicket.objects.filter(
                branch_id=branch_id, created_at__date__range=(start, end),
            ).select_related("outlet", "pos_check__table", "sent_by__user").prefetch_related("lines")
            return Response([{
                "sent_at": ticket.created_at.isoformat(),
                "ticket": ticket.ticket_number,
                "check": ticket.pos_check.reference,
                "outlet": ticket.outlet.name,
                "table": ticket.pos_check.table.code if ticket.pos_check.table_id else ticket.pos_check.table_reference or "Walk-in",
                "status": ticket.status,
                "items": len(ticket.lines.all()),
                "quantity": str(sum((line.quantity for line in ticket.lines.all()), Decimal("0"))),
                "sent_by": ticket.sent_by.user.get_full_name().strip() or ticket.sent_by.user.username,
                "seen_at": ticket.seen_at.isoformat() if ticket.seen_at else "",
                "processing_at": ticket.processing_at.isoformat() if ticket.processing_at else "",
                "ready_at": ticket.ready_at.isoformat() if ticket.ready_at else "",
            } for ticket in tickets])

        aggregates = {}
        for check in checks:
            entry = aggregates.setdefault(check.outlet.name, {
                "outlet": check.outlet.name, "checks_opened": 0, "open_checks": 0,
                "order_lines": 0, "draft_order_value": Decimal("0"), "voided_value": Decimal("0"),
                "kots_sent": 0, "kots_ready": 0,
            })
            entry["checks_opened"] += 1
            entry["open_checks"] += int(check.status == POSCheck.STATUS_OPEN)
        for line in POSOrderLine.objects.filter(pos_check__in=checks).select_related("pos_check__outlet"):
            entry = aggregates[line.pos_check.outlet.name]
            entry["order_lines"] += 1
            if line.voided_at:
                entry["voided_value"] += line.line_total
            else:
                entry["draft_order_value"] += line.line_total
        for ticket in KitchenOrderTicket.objects.filter(pos_check__in=checks).select_related("outlet"):
            entry = aggregates[ticket.outlet.name]
            entry["kots_sent"] += 1
            entry["kots_ready"] += int(ticket.status == KitchenOrderTicket.STATUS_READY)
        return Response([{
            **row,
            "draft_order_value": str(row["draft_order_value"]),
            "voided_value": str(row["voided_value"]),
            "report_note": "Operational POS evidence only; reconcile to posted revenue, cash and receivables before financial reporting.",
        } for row in sorted(aggregates.values(), key=lambda value: value["outlet"])])


class FinancialAccounts(FinancialBase):
    def get(self, request):
        scope = self.scope(request)
        return Response(list(LedgerAccount.objects.filter(branch_id=scope['branch_id']).order_by('code')
                             .values('code', 'name', 'kind', 'report_group', 'is_cash', 'is_active')))

    def post(self, request):
        scope = self.scope(request)
        data = AccountInput(data=request.data)
        data.is_valid(raise_exception=True)
        account = checked(create_account, **scope, **data.validated_data)
        return Response({'id': str(account.pk), 'code': account.code}, status=201)


class FinancialJournals(FinancialBase):
    def get(self, request):
        scope = self.scope(request)
        journals = LedgerJournal.objects.filter(branch_id=scope['branch_id']).order_by('-business_date', '-created_at').prefetch_related('lines__account')[:200]
        return Response([{'id': str(j.pk), 'source_key': j.source_key, 'business_date': j.business_date,
                          'status': j.status, 'evidence': j.evidence, 'is_opening': j.is_opening,
                          'lines': [{'account': l.account.code, 'debit': str(l.debit), 'credit': str(l.credit)}
                                    for l in j.lines.all()]} for j in journals])

    def post(self, request):
        scope = self.scope(request)
        data = JournalInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        values['lines'] = [(l['account'], l['debit'], l['credit']) for l in values['lines']]
        if values['source_key'].strip().lower().startswith(('asset-dep:','asset-acq:','asset-disposal:','member-invoice:','member-receipt:','pms-night:','pms-settlement:','customer-credit-receipt:','payroll-accrual:','event-advance:','event-apply:')):
            raise ValidationError('Reserved operational source reference.')
        journal = checked(prepare_journal, **scope, **values)
        return Response({'id': str(journal.pk), 'status': journal.status}, status=201)


class FinancialJournalAction(FinancialBase):
    def post(self, request, journal_id, action):
        scope = self.scope(request)
        if action not in ('approve', 'post'):
            raise ValidationError('Unknown journal action.')
        journal = checked(approve_journal if action == 'approve' else post_journal,
                          **scope, journal_id=journal_id)
        return Response({'id': str(journal.pk), 'status': journal.status})


class AssetInput(serializers.Serializer):
    tag = serializers.CharField(max_length=80)
    name = serializers.CharField(max_length=150)
    category = serializers.ChoiceField(choices=CATEGORY_CHOICES)
    opening_date = serializers.DateField()
    cost = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0)
    opening_depreciation = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0)
    residual_value = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0)
    annual_rate = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100)
    cost_account = serializers.CharField(max_length=50)
    accumulated_account = serializers.CharField(max_length=50)
    expense_account = serializers.CharField(max_length=50)
    evidence = serializers.CharField(max_length=4000)


class FinancialAssets(FinancialBase):
    def get(self, request):
        scope = self.scope(request)
        data = DateInput(data=request.query_params)
        data.is_valid(raise_exception=True)
        return Response(checked(asset_report, **scope, **data.validated_data))

    def post(self, request):
        scope = self.scope(request)
        data = AssetInput(data=request.data)
        data.is_valid(raise_exception=True)
        asset = checked(register_asset, **scope, **data.validated_data)
        return Response({'id': str(asset.pk), 'tag': asset.tag}, status=201)


class FinancialAssetReceipts(FinancialBase):
    """Read-only posted procurement evidence, not a capitalisation transaction."""
    def get(self, request):
        scope = self.scope(request)
        data = DateInput(data=request.query_params)
        data.is_valid(raise_exception=True)
        start, end = data.validated_data['start'], data.validated_data['end']
        if start > end:
            raise ValidationError('Start date must not exceed end date.')
        from apps.procurement.models import GoodsReceiptItem
        from core.constants.choices import GoodsReceiptStatus
        from .asset_acquisition import asset_receipt_filter, require_no_returns
        receipts = GoodsReceiptItem.objects.filter(
            asset_receipt_filter(),
            goods_receipt__purchase_order__requisition__branch_id=scope['branch_id'],
            goods_receipt__status=GoodsReceiptStatus.POSTED,
            goods_receipt__received_date__range=(start, end),
            inventory_changes_applied=True,
        ).select_related('goods_receipt__purchase_order__supplier', 'purchase_order_item', 'item__category__parent',
                         'store', 'direct_issue_department').order_by('-goods_receipt__received_date', 'item__name', 'pk')
        rows = []
        for receipt in receipts.iterator(chunk_size=250):
            try:
                quantity = receipt.inventory_post_quantity(require_accepted=True)
            except DjangoValidationError:
                rows.append({'id': str(receipt.pk), 'grn': receipt.goods_receipt.grn_number,
                             'date': receipt.goods_receipt.received_date.isoformat(), 'article': receipt.item.name,
                             'sku': receipt.item.sku, 'accepted_quantity': None, 'receipt_value_ugx': None,
                             'classification': receipt.item.get_business_type_display(),
                             'destination': str(receipt.store or receipt.direct_issue_department or ''),
                             'allocated_units': None, 'remaining_units': None, 'asset_tags': '', 'can_prepare': False,
                             'review_status': 'Inspection evidence incomplete — investigate'})
                continue
            if quantity <= 0:
                continue
            linked = list(receipt.fixed_assets.select_related('acquisition_journal').order_by('receipt_unit'))
            remaining = quantity - len(linked)
            eligible = quantity == quantity.to_integral_value() and quantity <= 100000 and remaining > 0
            review_status = 'Ready for Finance verification' if eligible else ('All units allocated' if remaining == 0 else 'Verify whole-unit asset quantity')
            try:
                require_no_returns(receipt)
            except DjangoValidationError:
                eligible = False
                review_status = 'Supplier return activity — reconcile first'
            rows.append({'id': str(receipt.pk), 'grn': receipt.goods_receipt.grn_number,
                         'date': receipt.goods_receipt.received_date.isoformat(), 'article': receipt.item.name,
                         'sku': receipt.item.sku, 'accepted_quantity': str(quantity),
                         'receipt_value_ugx': str((quantity * receipt.base_unit_cost).quantize(Decimal('0.01'))),
                         'classification': receipt.item.get_business_type_display(),
                         'destination': str(receipt.store or receipt.direct_issue_department or ''),
                         'allocated_units': len(linked), 'remaining_units': str(remaining),
                         'asset_tags': ', '.join(f'{a.tag} ({a.acquisition_journal.status})' for a in linked),
                         'can_prepare': eligible, 'review_status': review_status})
        return Response(rows)


class AssetAcquisitionInput(serializers.Serializer):
    receipt_id = serializers.UUIDField()
    tag = serializers.CharField(max_length=80)
    category = serializers.ChoiceField(choices=CATEGORY_CHOICES)
    in_service_date = serializers.DateField()
    location = serializers.CharField(max_length=150)
    serial_number = serializers.CharField(max_length=100,allow_blank=True,default='')
    residual_value = serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0)
    annual_rate = serializers.DecimalField(max_digits=5,decimal_places=2,min_value=0,max_value=100)
    cost_account = serializers.CharField(max_length=50)
    accumulated_account = serializers.CharField(max_length=50)
    expense_account = serializers.CharField(max_length=50)
    offset_account = serializers.CharField(max_length=50)
    evidence = serializers.CharField(max_length=4000,min_length=12)
    confirm_unposted = serializers.BooleanField()

class FinancialAssetAcquisitions(FinancialBase):
    def post(self, request):
        from .asset_acquisition import prepare_acquisition
        scope = self.scope(request)
        data = AssetAcquisitionInput(data=request.data)
        data.is_valid(raise_exception=True)
        asset = checked(prepare_acquisition, **scope, **data.validated_data)
        return Response({'id':str(asset.pk),'tag':asset.tag,'journal':str(asset.acquisition_journal_id),'status':'draft'},status=201)


class DepreciationInput(serializers.Serializer):
    period_end = serializers.DateField()


class FinancialAssetDepreciation(FinancialBase):
    def post(self, request, asset_id):
        scope = self.scope(request)
        data = DepreciationInput(data=request.data)
        data.is_valid(raise_exception=True)
        entry = checked(prepare_depreciation, **scope, asset_id=asset_id, **data.validated_data)
        return Response({'id': str(entry.pk), 'journal': str(entry.journal_id), 'amount': str(entry.amount)}, status=201)


class ReconciliationInput(serializers.Serializer):
    account_code = serializers.CharField(max_length=50)
    as_of = serializers.DateField()
    source_type = serializers.ChoiceField(choices=['bank','cash','inventory','supplier','customer','payroll','other'])
    source_balance = serializers.DecimalField(max_digits=22, decimal_places=2)
    evidence = serializers.CharField(max_length=4000)


class FinancialReconciliations(FinancialBase):
    def get(self, request):
        scope = self.scope(request)
        data = DateInput(data=request.query_params)
        data.is_valid(raise_exception=True)
        return Response(checked(reconciliation_register, **scope, **data.validated_data))

    def post(self, request):
        scope = self.scope(request)
        data = ReconciliationInput(data=request.data)
        data.is_valid(raise_exception=True)
        entry = checked(prepare_reconciliation, **scope, **data.validated_data)
        return Response({'id':str(entry.pk)}, status=201)


class FinancialReconciliationConfirm(FinancialBase):
    def post(self, request, entry_id):
        entry = checked(confirm_reconciliation, **self.scope(request), entry_id=entry_id)
        return Response({'id':str(entry.pk),'status':'confirmed'})
