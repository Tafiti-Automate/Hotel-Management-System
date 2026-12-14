"""Read-only, cutoff-based customer source reconciliation; no inferred allocations."""
from collections import defaultdict
from decimal import Decimal
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from .financial_reports import FinancialBase
from .ledger_models import LedgerJournal, LedgerLine
from apps.hospitality.models import AccommodationNight, POSAccountCharge, MembershipInvoice

ZERO = Decimal('0.00')
LIMIT = 5000


def bounded(q):
    rows = list(q[:LIMIT + 1])
    if len(rows) > LIMIT:
        raise ValidationError('More than 5,000 source documents in a category; archived/paginated reporting is required.')
    return rows


def money(value):
    return format(value, '.2f')


def age_bucket(days):
    if days <= 0:
        return 'current'
    if days <= 30:
        return '1–30'
    if days <= 60:
        return '31–60'
    if days <= 90:
        return '61–90'
    return '91+'


def original_account(row, branch, gross):
    lines = list(row.journal.lines.filter(account__kind='asset', account__is_cash=False,
                                         debit__gt=0, credit=0).select_related('account'))
    if len(lines) != 1 or lines[0].debit != gross or lines[0].account.branch_id != branch:
        raise ValueError('Original posted receivable account does not match source amount.')
    return lines[0].account


def allocated(rows, branch, as_of, account):
    posted = ZERO
    pending = ZERO
    for r in rows:
        j = r.journal
        if j.business_date > as_of:
            continue
        if j.branch_id != branch or r.amount <= 0:
            raise ValueError('Invalid allocation property or amount.')
        credits = list(j.lines.filter(account=account, credit__gt=0, debit=0))
        if len(credits) != 1 or credits[0].credit != r.amount:
            raise ValueError('Allocation journal does not credit original receivable.')
        if j.status == 'posted':
            posted += r.amount
        else:
            pending += r.amount
    return posted, pending


def receivables(branch, as_of):
    rows, exceptions = [], []
    by_account = defaultdict(lambda: ZERO)
    accounts = {}
    customers = defaultdict(lambda: {'charged': ZERO, 'allocated': ZERO, 'balance': ZERO})
    names = {}
    base = dict(journal__branch_id=branch, journal__status='posted', journal__business_date__lte=as_of)
    nights = bounded(AccommodationNight.objects.filter(folio__branch_id=branch, **base)
                     .select_related('folio__reservation__customer','agreement','journal').order_by('journal__business_date','pk'))
    charges = bounded(POSAccountCharge.objects.filter(pos_check__branch_id=branch,
                     method__in=('room_charge','credit_sale','event_charge'), **base)
                     .select_related('customer','folio__reservation','pos_check','session','authorization','journal')
                     .order_by('journal__business_date','pk'))
    invoices = bounded(MembershipInvoice.objects.filter(member__branch_id=branch, **base)
                       .select_related('member__customer','plan','journal','receivable').order_by('journal__business_date','pk'))
    for source in [*nights, *charges, *invoices]:
        if isinstance(source, AccommodationNight):
            kind = 'accommodation'
            ref = source.folio.reservation.reference + ' / ' + source.night.isoformat()
            customer = source.folio.reservation.customer
            gross = source.gross
            due = None
            links = list(source.settlements.select_related('journal'))
            valid = source.agreement.reservation_id == source.folio.reservation_id and source.folio.reservation.branch_id == branch
            valid = valid and all(s.branch_id == branch and s.folio_id == source.folio_id for s in links)
        elif isinstance(source, POSAccountCharge):
            kind, ref, customer, gross, due = source.method, source.reference, source.customer, source.gross, None
            folio_links = list(source.folio_settlements.select_related('journal'))
            deposits = list(source.deposit_allocations.select_related('journal','deposit'))
            receipts = list(source.credit_receipts.select_related('journal'))
            from .event_finance_models import EventAdvanceAllocation
            from .event_finance import allocation_matches_charge
            event_allocations=list(EventAdvanceAllocation.objects.filter(charge=source).select_related('journal','advance__booking','advance__journal'))
            links = folio_links + deposits + receipts + event_allocations
            valid = source.session.branch_id == branch and source.pos_check.status == 'settled' and source.business_date == source.journal.business_date
            if kind == 'room_charge':
                valid = valid and not receipts and not event_allocations and bool(source.folio_id and source.folio.branch_id == branch and source.folio.reservation.branch_id == branch and source.folio.reservation.customer_id == source.customer_id)
                valid = valid and all(s.branch_id == branch and s.folio_id == source.folio_id for s in folio_links)
                valid = valid and all(s.deposit.reservation_id == source.folio.reservation_id for s in deposits) if source.folio_id else False
            else:
                valid = valid and not folio_links and not deposits and all(r.branch_id == branch for r in receipts)
                valid = valid and all(allocation_matches_charge(a,source,branch) for a in event_allocations)
                if kind == 'event_charge':
                    valid = valid and bool(source.authorization_id and source.authorization.branch_id == branch and source.authorization.customer_id == source.customer_id and source.authorization.outlet_id == source.pos_check.outlet_id and source.authorization.method == kind)
        else:
            kind, ref, customer, gross, due = 'membership', str(source.pk), source.member.customer, source.amount, source.due
            links = list(source.receipts.select_related('journal'))
            valid = source.plan.branch_id == branch and all(s.branch_id == branch for s in links)
        try:
            if not valid or not customer or gross <= 0:
                raise ValueError('Source document links do not reconcile.')
            account = original_account(source, branch, gross)
            if isinstance(source, MembershipInvoice) and source.receivable_id != account.pk:
                raise ValueError('Membership receivable account mismatch.')
            posted, pending = allocated(links, branch, as_of, account)
            if posted + pending > gross:
                raise ValueError('Allocations exceed original charge.')
        except ValueError as exc:
            exceptions.append(dict(reference=ref, reason=str(exc)))
            continue
        balance = gross - posted
        date = source.journal.business_date
        days = max(0, (as_of - (due or date)).days)
        accounts[account.pk] = account
        by_account[account.pk] += balance
        key = str(customer.pk)
        names[key] = customer.name
        for field, value in [('charged',gross),('allocated',posted),('balance',balance)]:
            customers[key][field] += value
        rows.append(dict(id=str(source.pk),customer=customer.name,source=kind,reference=ref,
                         charge_date=date.isoformat(),due_date=due.isoformat() if due else '',
                         age_basis='due_date' if due else 'charge_date',age_days=days,
                         age_bucket=age_bucket(days),account=account.code,charged=money(gross),
                         posted_allocations=money(posted),pending_allocations=money(pending),
                         balance=money(balance),status='settled' if balance == 0 else 'outstanding'))
    summary = []
    for aid, account in sorted(accounts.items(),key=lambda entry:entry[1].code):
        gl = LedgerLine.objects.filter(account_id=aid,journal__branch_id=branch,
                  journal__status='posted',journal__business_date__lte=as_of).aggregate(d=Sum('debit'),c=Sum('credit'))
        balance = (gl['d'] or ZERO) - (gl['c'] or ZERO)
        summary.append(dict(account=account.code,tracked_balance=money(by_account[aid]),
                            gl_balance=money(balance),difference=money(balance-by_account[aid])))
    customer_rows = [dict(customer_id=k,customer=names[k],**{f:money(v) for f,v in vals.items()})
                     for k,vals in sorted(customers.items(),key=lambda entry:(names[entry[0]],entry[0]))]
    opening = LedgerJournal.objects.filter(branch_id=branch,is_opening=True,status='posted',business_date__lte=as_of).exists()
    notices = [
        {'label':'Provisional source register, not a complete AR subledger. Manual GL adjustments, legacy opening customer balances and unallocated credit/event receipts are not inferred. Only accounts observed in valid source documents are compared; zero difference does not certify completeness.'},
        {'label':'Only membership has a recorded due date. Other ages are elapsed days from posting, not overdue days. As-of uses journal business date, not historical knowledge at the time.'},
        {'label':'Posted opening journal exists; customer opening allocations still require reconciliation.' if opening else 'No posted opening journal by cutoff; balances are incomplete.'},
    ]
    if exceptions:
        notices.append({'label':'Source exceptions are excluded from totals; investigate before using this report.'})
    return dict(customer_receivables=rows,ar_summary=summary,ar_customers=customer_rows,ar_exceptions=exceptions,notices=notices)


class CustomerReceivables(FinancialBase):
    def get(self, request):
        scope = self.scope(request)
        if request.user.is_superuser or not request.user.groups.filter(name__in=('Financial Manager','General Manager')).exists() or request.user.groups.filter(name='System Administrator').exists():
            raise PermissionDenied('Finance or GM customer receivables access required.')
        as_of = serializers.DateField().run_validation(request.query_params.get('as_of'))
        if as_of > timezone.localdate():
            raise ValidationError('Choose a cutoff no later than today.')
        result = Response(receivables(scope['branch_id'],as_of))
        result['Cache-Control'] = 'no-store'
        return result
