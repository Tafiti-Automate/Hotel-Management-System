"""Completed-day reconciliation and native GL cutoff, not a transaction-date override."""
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import json
from django.db import transaction
from django.db.models import Sum,Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError,PermissionDenied,NotFound
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerJournal, LedgerLine
from apps.materials_control.models import FiscalPeriod,POSImportBatch
from apps.inventory.models import StoreLocation
from .models import (HotelNightAudit,Reservation,GuestFolio,AccommodationNight,GuestCheckout,POSDayClosure,
    POSCheck,CashierSession,POSCashReceipt,POSAccountCharge,POSCashReversal,ReservationDeposit,
    ReservationDepositAllocation,FolioSettlement,POSElectronicEvidence)
from .services import assigned_employee, require_property
from .night_audit_detail import audit_details
ZERO=Decimal('0.00')
ROLES=('Financial Manager','General Manager','Front Office Manager')
def scope(request,role=None):
    if request.user.is_superuser or not request.user.groups.filter(name__in=(role,) if role else ROLES).exists():
        raise PermissionDenied('Assigned hotel audit role required.')
    branch=assigned_employee(request.user).branch_id
    require_property(request.user,branch)
    return branch
def amount(q,field):
    return q.aggregate(t=Sum(field))['t'] or ZERO
def money(v):return format(v,'.2f')
def next_date(branch):
    last=HotelNightAudit.objects.filter(branch_id=branch,status='closed').order_by('-business_date').first()
    if last:return last.business_date+timedelta(days=1)
    first=HotelNightAudit.objects.filter(branch_id=branch).order_by('business_date').first()
    return first.business_date if first else timezone.localdate()-timedelta(days=1)
def fingerprint(data):
    return sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def report(branch,day):
    blockers=[]
    def block(n,label):
        if n:blockers.append(str(n)+' '+label)
    if day>=timezone.localdate():blockers.append('Only a completed local business date can be audited.')
    if day!=next_date(branch):blockers.append('Select the next sequential audit date.')
    periods=FiscalPeriod.objects.filter(branch_id=branch,start_date__lte=day,end_date__gte=day)
    if periods.count()!=1 or not periods.filter(status=FiscalPeriod.STATUS_OPEN).exists():
        blockers.append('Exactly one open fiscal period required.')
    journals=LedgerJournal.objects.filter(branch_id=branch,business_date__lte=day)
    posted=journals.filter(status='posted')
    if posted.filter(is_opening=True,business_date__lt=day).count()!=1:
        blockers.append('Verified posted opening balance dated before this day required.')
    block(journals.exclude(status='posted').count(),'unposted internal GL journals on or before cutoff')
    month_end_state={}
    from apps.finance.asset_calculation import month_end
    if day==month_end(day) and day<timezone.localdate():
        from apps.finance.month_end_accruals import payroll_readiness,depreciation_readiness
        payroll_issues,payroll_state=payroll_readiness(branch,day)
        asset_issues,asset_state=depreciation_readiness(branch,day)
        blockers.extend(payroll_issues+asset_issues)
        month_end_state={'payroll':payroll_state,'assets':asset_state}
    day_journals=posted.filter(business_date=day,is_opening=False)
    lines=LedgerLine.objects.filter(journal__in=day_journals)
    block(lines.exclude(account__branch_id=branch).count(),'cross-property journal lines')
    debit=amount(lines,'debit');credit=amount(lines,'credit')
    if debit!=credit:blockers.append('Daily internal GL is not balanced.')
    # Source rows are operational totals. Do not add gross room charges again
    # when folio payments or deposit applications clear their receivables.
    nights=AccommodationNight.objects.filter(folio__branch_id=branch,night=day)
    # A scheduled group charge must still match its frozen nightly contract at close.
    from .accommodation_billing import validate_night_post
    from django.core.exceptions import ValidationError as NightSourceError
    invalid_group_nights=0
    for n in nights.filter(journal__status='posted',agreement__reservation__booking_member__isnull=False).select_related('journal'):
        try:validate_night_post(n.journal)
        except NightSourceError:invalid_group_nights+=1
    block(invalid_group_nights,'posted group room nights differ from contracted pricing')
    from .models import POSElectronicReceipt
    electronic=POSElectronicReceipt.objects.filter(pos_check__branch_id=branch,business_date=day)
    cash=POSCashReceipt.objects.filter(pos_check__branch_id=branch,business_date=day)
    pos=POSAccountCharge.objects.filter(pos_check__branch_id=branch,business_date=day)
    sales=pos.exclude(method__in=('house_use','complimentary'))
    from .models import POSItemReturn
    items=POSItemReturn.objects.filter(snapshot__receipt__pos_check__branch_id=branch,status='paid',journal__business_date=day)
    refunds=POSCashReversal.objects.filter(receipt__pos_check__branch_id=branch,status='paid',journal__business_date=day)
    deposits=ReservationDeposit.objects.filter(session__branch_id=branch,business_date=day)
    allocations=ReservationDepositAllocation.objects.filter(deposit__session__branch_id=branch,journal__business_date=day)
    settlements=FolioSettlement.objects.filter(branch_id=branch,journal__business_date=day)
    for label,q in [('room nights',nights),('cash receipts',cash),('electronic receipts',electronic),('account charges',pos),('refunds',refunds),('item refunds',items),('deposits',deposits),('deposit applications',allocations),('folio settlements',settlements)]:
        block(q.exclude(journal__branch_id=branch,journal__business_date=day,journal__status='posted').count(),label+' lacking matching posted daily journal')
    imports=POSImportBatch.objects.filter(outlet__branch_id=branch,business_date=day)
    block(imports.count(),'external POS import batches require separate reconciliation (unsupported by native audit)')
    checks=POSCheck.objects.filter(branch_id=branch,created_at__date__lte=day)
    block(checks.filter(status='open').count(),'unresolved POS checks opened by cutoff')
    block(checks.filter(Q(cash_receipt__business_date__gt=day)|Q(account_charge__business_date__gt=day)|Q(electronic_receipt__business_date__gt=day)).count(),'checks settled after cutoff; resolve cross-date activity')
    block(POSElectronicEvidence.objects.filter(pos_check__in=checks,status__in=('pending','matched')).count(),'unresolved electronic payment evidence')
    block(POSItemReturn.objects.filter(snapshot__receipt__pos_check__in=checks,status__in=('pending','approved')).count(),'pending item refunds')
    block(POSCashReversal.objects.filter(receipt__pos_check__in=checks,status__in=('pending','approved')).count(),'pending cash refund requests')
    tills=CashierSession.objects.filter(branch_id=branch,opened_at__date__lte=day)
    block(tills.filter(Q(status='open')|Q(closed_at__date__gt=day)).count(),'till sessions not closed by cutoff')
    outlet_ids=set()
    for q,field in [(cash,'pos_check__outlet_id'),(electronic,'pos_check__outlet_id'),(pos,'pos_check__outlet_id'),(refunds,'receipt__pos_check__outlet_id'),(items,'snapshot__receipt__pos_check__outlet_id'),(deposits,'session__outlet_id'),(tills.filter(opened_at__date=day),'outlet_id'),(checks.filter(created_at__date=day),'outlet_id')]:
        outlet_ids.update(q.values_list(field,flat=True))
    closures=POSDayClosure.objects.filter(outlet__branch_id=branch,business_date=day).select_related('outlet').order_by('outlet_id')
    outlet_rows=[]
    closed_ids=set()
    for c in closures:
        closed_ids.add(c.outlet_id)
        s=c.snapshot
        if Decimal(s.get('electronic_sales','0'))!=(amount(electronic.filter(pos_check__outlet_id=c.outlet_id),'gross')-amount(electronic.filter(pos_check__outlet_id=c.outlet_id),'cash_amount')) or Decimal(s.get('cash_sales','0'))!=(amount(cash.filter(pos_check__outlet_id=c.outlet_id),'gross')+amount(electronic.filter(pos_check__outlet_id=c.outlet_id),'cash_amount')) or Decimal(s.get('account_sales','0'))!=amount(sales.filter(pos_check__outlet_id=c.outlet_id),'gross') or Decimal(s.get('cash_refunds','0'))!=(amount(refunds.filter(receipt__pos_check__outlet_id=c.outlet_id),'amount')+amount(items.filter(snapshot__receipt__pos_check__outlet_id=c.outlet_id),'snapshot__gross')) or Decimal(s.get('cash_deposits','0'))!=amount(deposits.filter(session__outlet_id=c.outlet_id),'amount'):
            blockers.append('Outlet closure totals differ from native source records: '+c.outlet.name)
        outlet_rows.append(dict(outlet=c.outlet.name,status='closed',id=str(c.pk),fingerprint=s.get('fingerprint',''),cash=s.get('cash_sales','0.00'),variance=s.get('cash_variance','0.00')))
    for outlet in StoreLocation.objects.filter(pk__in=outlet_ids-closed_ids,branch_id=branch).order_by('pk'):
        blockers.append('Missing native POS day closure: '+outlet.name)
        outlet_rows.append(dict(outlet=outlet.name,status='missing',id=str(outlet.pk),fingerprint='',cash='0.00',variance='0.00'))
    # Occupancy at the cutoff comes from actual arrival and recorded departure,
    # never today's room status. Legacy departures without evidence are flagged.
    stays=Reservation.objects.filter(branch_id=branch,checked_in_at__date__lte=day).select_related('room','rate_agreement','folio__checkout_record').order_by('pk')
    occupancy=[];arrivals=0;departures=0;stay_exceptions=[]
    posted_folio_ids=set(nights.filter(journal__status='posted',journal__branch_id=branch,journal__business_date=day).values_list('folio_id',flat=True))
    def stay_exception(r,kind,reason):
        blockers.append(reason+': '+r.reference)
        stay_exceptions.append(dict(id=str(r.pk),reference=r.reference,kind=kind,arrival=r.arrival_date.isoformat(),departure=r.departure_date.isoformat(),reason=reason))
    for r in stays:
        entered=timezone.localtime(r.checked_in_at).date()
        if entered==day:arrivals+=1
        folio=getattr(r,'folio',None)
        if folio and folio.branch_id!=branch:folio=None
        departure=getattr(folio,'checkout_record',None) if folio else None
        if departure:
            left=timezone.localtime(departure.closed_at).date()
            if left==day:departures+=1
            if left<=day:continue
        elif r.status!='checked_in':
            if r.departure_date>=day:stay_exception(r,'departure_evidence','Missing verified departure evidence')
            continue
        occupancy.append(dict(reservation=r.reference,current_room=r.room.number if r.room_id and r.room.branch_id==branch else 'Unassigned'))
        if day>=r.departure_date:
            stay_exception(r,'overstay','Unresolved stay date exception (overstay)')
        elif entered!=r.arrival_date:
            stay_exception(r,'arrival_mismatch','Unresolved stay date exception (arrival differs)')
        elif not folio or not hasattr(r,'rate_agreement') or folio.pk not in posted_folio_ids:
            stay_exception(r,'night_missing','Missing posted nightly accommodation charge')
    # Cutoff-based guest balances, not today's live folio totals.
    posted_nights=AccommodationNight.objects.filter(folio__branch_id=branch,journal__branch_id=branch,journal__status='posted',journal__business_date__lte=day)
    posted_pos=POSAccountCharge.objects.filter(folio__branch_id=branch,method='room_charge',journal__branch_id=branch,journal__status='posted',journal__business_date__lte=day)
    posted_apps=ReservationDepositAllocation.objects.filter(charge__folio__branch_id=branch,journal__branch_id=branch,journal__status='posted',journal__business_date__lte=day)
    posted_settle=FolioSettlement.objects.filter(branch_id=branch,journal__branch_id=branch,journal__status='posted',journal__business_date__lte=day)
    posted_deposits=ReservationDeposit.objects.filter(reservation__branch_id=branch,journal__branch_id=branch,journal__status='posted',journal__business_date__lte=day)
    guest_apps=amount(posted_apps,'amount')+amount(posted_settle.filter(deposit__isnull=False),'amount')
    guest_paid=amount(posted_settle.filter(deposit__isnull=True),'amount')
    guest_ar=amount(posted_nights,'gross')+amount(posted_pos,'gross')-guest_apps-guest_paid
    guest_advances=amount(posted_deposits,'amount')-guest_apps
    if guest_ar<0 or guest_advances<0:blockers.append('Negative guest receivable or unapplied advance balance requires reconciliation.')
    net_room=amount(nights,'net')
    net_pos=amount(cash,'net')+amount(electronic,'net')+amount(sales,'net')-amount(refunds,'receipt__net')-amount(items,'snapshot__gross')+amount(items,'snapshot__tax')
    # Include daily GL content and earlier journal status identifiers to catch
    # changes between preparation and approval, even when totals are unchanged.
    journal_state=[[str(pk),status,date.isoformat()] for pk,status,date in journals.order_by('pk').values_list('pk','status','business_date')]
    line_state=[[str(pk),str(a),money(d),money(c)] for pk,a,d,c in lines.order_by('pk').values_list('pk','account_id','debit','credit')]
    advanced=audit_details(branch=branch,day=day,lines=lines,journals=journals,nights=nights,cash=cash,electronic=electronic,
        sales=sales,refunds=refunds,items=items,outlet_ids=outlet_ids|closed_ids,closures=closures,posted_nights=posted_nights,
        posted_pos=posted_pos,posted_apps=posted_apps,posted_settle=posted_settle,posted_deposits=posted_deposits,
        stay_exceptions=stay_exceptions,blockers=blockers,digest=fingerprint)
    data=dict(business_date=day.isoformat(),next_audit_date=next_date(branch).isoformat(),status='open',blockers=blockers,can_submit=not blockers,
        accommodation_gross=money(amount(nights,'gross')),accommodation_net=money(net_room),pos_net=money(net_pos),
        pos_cash_sales=money(amount(cash,'gross')+amount(electronic,'cash_amount')),pos_electronic_sales=money(amount(electronic,'gross')-amount(electronic,'cash_amount')),pos_account_sales=money(amount(sales,'gross')),pos_refunds=money(amount(refunds,'amount')+amount(items,'snapshot__gross')),
        room_charge_subset=money(amount(pos.filter(method='room_charge'),'gross')),
        output_tax=money(amount(nights,'tax')+amount(cash,'tax')+amount(electronic,'tax')+amount(sales,'tax')-amount(refunds,'receipt__tax')-amount(items,'snapshot__tax')),
        deposits_received=money(amount(deposits,'amount')),deposit_applications=money(amount(allocations,'amount')+amount(settlements.filter(deposit__isnull=False),'amount')),
        bank_folio_receipts=money(amount(settlements.filter(deposit__isnull=True),'amount')),
        guest_receivables_at_cutoff=money(guest_ar),guest_advances_at_cutoff=money(guest_advances),
        gl_debit=money(debit),gl_credit=money(credit),gl_revenue=money(amount(lines.filter(account__kind='revenue'),'credit')-amount(lines.filter(account__kind='revenue'),'debit')),
        posted_journals=day_journals.count(),arrivals=arrivals,departures=departures,inhouse_count=len(occupancy),occupancy=occupancy,outlets=outlet_rows,
        ledger_digest=fingerprint([journal_state,line_state]),month_end_accruals=month_end_state,advanced=advanced,notice='Native hotel operational sources and internal GL only. No fiscal invoice, external bank reconciliation, or historical room capacity certification.')
    data['fingerprint']=fingerprint(data)
    return data
def record_data(r):
    return dict(id=str(r.pk),date=r.business_date.isoformat(),status=r.status,evidence=r.evidence,review_note=r.review_note,prepared_by=r.prepared_by.get_username(),closed_by=r.closed_by.get_username() if r.closed_by_id else '',snapshot=r.snapshot)
class Input(serializers.Serializer):
    business_date=serializers.DateField()
    fingerprint=serializers.RegexField(r'^[a-f0-9]{64}$')
    evidence=serializers.CharField(min_length=12,max_length=500)
class Decision(serializers.Serializer):
    id=serializers.UUIDField()
    note=serializers.CharField(min_length=12,max_length=500)
class NightAudit(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        branch=scope(request)
        day=next_date(branch)
        if request.query_params.get('business_date'):
            s=serializers.DateField()
            day=s.run_validation(request.query_params['business_date'])
        saved=HotelNightAudit.objects.filter(branch_id=branch,business_date=day,status='closed').first()
        data=saved.snapshot if saved else report(branch,day)
        history=HotelNightAudit.objects.filter(branch_id=branch).select_related('prepared_by','closed_by').order_by('-business_date','-prepared_at')[:60]
        next_day=next_date(branch)
        local_today=timezone.localdate()
        last=HotelNightAudit.objects.filter(branch_id=branch,status='closed').order_by('-business_date').values_list('business_date',flat=True).first()
        submitted=HotelNightAudit.objects.filter(branch_id=branch,business_date=next_day,status='submitted').exists()
        date_control=dict(local_date=local_today.isoformat(),next_audit_date=next_day.isoformat(),
                          last_closed_date=last.isoformat() if last else None,
                          completed_dates_due=max((local_today-next_day).days,0),
                          status='submitted' if submitted else 'due' if next_day<local_today else 'waiting',
                          transaction_dating='local_calendar')
        response=Response(dict(report={**data,'status':'closed','can_submit':False} if saved else data,history=[record_data(r) for r in history],date_control=date_control))
        response['Cache-Control']='no-store';return response
    @transaction.atomic
    def post(self,request):
        action=request.data.get('action')
        if action=='submit':
            branch=scope(request,'Financial Manager')
            form=Input(data=request.data);form.is_valid(raise_exception=True);v=form.validated_data
            Branch.objects.select_for_update().get(pk=branch)
            snapshot=report(branch,v['business_date'])
            if not snapshot['can_submit']:raise ValidationError(snapshot['blockers'])
            if snapshot['fingerprint']!=v['fingerprint']:raise ValidationError('Reconciliation changed; refresh before submitting.')
            if HotelNightAudit.objects.filter(branch_id=branch,business_date=v['business_date'],status__in=('submitted','closed')).exists():
                raise ValidationError('Audit already submitted or closed.')
            r=HotelNightAudit.objects.create(branch_id=branch,business_date=v['business_date'],prepared_by=request.user,evidence=v['evidence'],fingerprint=v['fingerprint'],snapshot=snapshot)
            return Response(record_data(r),status=201)
        if action not in ('close','reject'):raise ValidationError('Unknown audit action.')
        branch=scope(request,'General Manager')
        form=Decision(data=request.data);form.is_valid(raise_exception=True);v=form.validated_data
        Branch.objects.select_for_update().get(pk=branch)
        r=HotelNightAudit.objects.select_for_update().filter(branch_id=branch,pk=v['id']).first()
        if not r:raise NotFound('Audit not found in your property.')
        if r.status!='submitted' or r.prepared_by_id==request.user.pk:raise ValidationError('Independent review of submitted audit required.')
        if action=='close':
            snapshot=report(branch,r.business_date)
            if not snapshot['can_submit'] or snapshot['fingerprint']!=r.fingerprint:
                raise ValidationError('Reconciliation changed or is blocked. Reject and prepare a fresh audit.')
            r.status='closed'
        else:r.status='rejected'
        r.review_note=v['note'];r.closed_by=request.user;r.closed_at=timezone.now()
        r.save(update_fields=['status','review_note','closed_by','closed_at'])
        return Response(record_data(r))
