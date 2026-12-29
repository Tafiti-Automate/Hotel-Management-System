"""Controlled accommodation charges; no automatic checkout or payment collection."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.ledger_service import prepare_journal
from .models import (RoomType, Reservation, GuestFolio, RoomRatePlan, StayRateAgreement,
    AccommodationNight, POSAccountCharge, ReservationDeposit, ReservationDepositAllocation)
from .services import assigned_employee

ZERO=Decimal('0.00')
ROLES=('Financial Manager','General Manager','Front Office Manager','Receptionist')
def scope(request):
    if request.user.is_superuser or not request.user.groups.filter(name__in=ROLES).exists():
        raise PermissionDenied('Assigned front office or finance role required.')
    return assigned_employee(request.user)
def get(q,pk):
    row=q.filter(pk=pk).first()
    if row is None:raise NotFound('Record not found in your property.')
    return row
def fields(cls,request):
    s=cls(data=request.data);s.is_valid(raise_exception=True);return s.validated_data
def bounded(q):
    rows=list(q[:5001])
    if len(rows)>5000:raise ValidationError('Too many records; contact Finance to archive or narrow this register.')
    return rows
def split_tax(gross,rate):
    net=(gross*100/(100+rate)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    return net,gross-net
def actual_nights(res):
    if not res.checked_in_at:return []
    start=max(res.arrival_date,timezone.localtime(res.checked_in_at).date())
    end=min(res.departure_date,timezone.localdate())
    return [start+timedelta(days=n) for n in range(max(0,(end-start).days))]
class RateInput(serializers.Serializer):
    room_type=serializers.UUIDField()
    name=serializers.CharField(max_length=100)
    gross=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    tax_rate=serializers.DecimalField(max_digits=5,decimal_places=2,min_value=Decimal('0'),max_value=Decimal('100'))
    valid_from=serializers.DateField()
    valid_to=serializers.DateField()
class AgreementInput(serializers.Serializer):
    reservation=serializers.UUIDField()
    plan=serializers.UUIDField()
    evidence=serializers.CharField(min_length=12,max_length=250)
class NightInput(serializers.Serializer):
    folio=serializers.UUIDField()
    through=serializers.DateField()
    receivable=serializers.CharField(max_length=50,required=False,allow_blank=True,default='')
    revenue=serializers.CharField(max_length=50,required=False,allow_blank=True,default='')
    tax_account=serializers.CharField(max_length=50,required=False,allow_blank=True,default='')
def account(branch,code,kind):
    row=LedgerAccount.objects.filter(branch_id=branch,code=code,kind=kind,is_cash=False,is_active=True).first()
    if not row:raise ValidationError('Select active property '+kind+' account.')
    return row
def contracted_rate_summary(reservation):
    from apps.front_office_booking.pricing import contracted_schedule
    agreement=getattr(reservation,'rate_agreement',None)
    schedule=contracted_schedule(agreement) if agreement else []
    gross_values={row['gross'] for row in schedule}
    return dict(has_agreement=bool(agreement),
        agreed_rate=(next(iter(gross_values)) if len(gross_values)==1 else None) if schedule else str(agreement.gross) if agreement else None,
        agreed_rate_schedule=schedule,
        contracted_total=str(sum((Decimal(row['gross']) for row in schedule),ZERO)) if schedule else None)

def folio_summary(folio):
    nights=list(folio.accommodation_nights.select_related('journal').order_by('night'))
    charges=list(POSAccountCharge.objects.filter(folio=folio,method='room_charge',pos_check__branch_id=folio.branch_id,journal__branch_id=folio.branch_id).select_related('journal'))
    deposits=list(ReservationDeposit.objects.filter(reservation=folio.reservation,session__branch_id=folio.branch_id,journal__branch_id=folio.branch_id).select_related('journal'))
    allocations=list(ReservationDepositAllocation.objects.filter(deposit__in=deposits,charge__in=charges,journal__branch_id=folio.branch_id).select_related('journal'))
    def total(rows,field,status=True):
        return sum((getattr(r,field) for r in rows if (r.journal.status=='posted')==status),ZERO)
    from .folio_settlement import settlement_details, checkout_blockers
    settlements=list(folio.settlements.select_related('journal'))
    applications=[s for s in settlements if s.deposit_id]
    payments=[s for s in settlements if not s.deposit_id]
    ac=total(nights,'gross');pos=total(charges,'gross');applied=total(allocations,'amount')+total(applications,'amount')
    paid=total(payments,'amount')
    return dict(id=str(folio.pk),reservation_id=str(folio.reservation_id),room=folio.reservation.room.number if folio.reservation.room_id else None,arrival=folio.reservation.arrival_date.isoformat(),departure=folio.reservation.departure_date.isoformat(),name=folio.reservation.reference+' · '+folio.reservation.customer.name,
        accommodation=str(ac),pos=str(pos),applied=str(applied),payments=str(paid),posted_balance=str(ac+pos-applied-paid),
        pending_charges=str(total(nights,'gross',False)+total(charges,'gross',False)),
        unapplied_deposits=str(total(deposits,'amount')-applied),
        pending_deposits=str(total(deposits,'amount',False)),pending_allocations=str(total(allocations,'amount',False)+total(applications,'amount',False)),pending_payments=str(total(payments,'amount',False)),
        missing_nights=len(set(actual_nights(folio.reservation))-{r.night for r in nights}),
        status=folio.status,checkout_blockers=checkout_blockers(folio),**settlement_details(folio),
        overstay=folio.reservation.status=='checked_in' and folio.reservation.departure_date<timezone.localdate(),
        **contracted_rate_summary(folio.reservation),
        nights=[dict(id=str(r.pk),night=r.night.isoformat(),gross=str(r.gross),net=str(r.net),tax=str(r.tax),status=r.journal.status) for r in nights])
def validate_night_post(journal):
    n=AccommodationNight.objects.filter(journal=journal,folio__branch_id=journal.branch_id,agreement__reservation__branch_id=journal.branch_id).select_related('folio','agreement').first()
    if not n or n.folio.reservation_id!=n.agreement.reservation_id or n.night!=journal.business_date or journal.source_key!=f'pms-night:{n.folio_id}:{n.night}':
        raise DjangoValidationError('Accommodation journal source linkage mismatch.')
    from apps.front_office_booking.pricing import contracted_night
    gross,rate=contracted_night(n.agreement,n.night)
    if n.gross != gross or (n.net,n.tax)!=split_tax(gross,rate):
        raise DjangoValidationError('Accommodation charge differs from contracted rate.')
    rows=list(journal.lines.select_related('account'))
    debits=[r for r in rows if r.debit]
    credits=[r for r in rows if r.credit]
    if len(debits)!=1 or debits[0].account.kind!='asset' or debits[0].account.is_cash or debits[0].debit!=n.gross:
        raise DjangoValidationError('Accommodation receivable does not match source.')
    if (sum((r.credit for r in credits if r.account.kind=='revenue'),ZERO)!=n.net or
        sum((r.credit for r in credits if r.account.kind=='liability'),ZERO)!=n.tax or
        any(r.account.kind not in ('revenue','liability') for r in credits)):
        raise DjangoValidationError('Accommodation revenue or tax does not match source.')

class AccommodationBilling(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        emp=scope(request);branch=emp.branch_id
        plans=bounded(RoomRatePlan.objects.filter(room_type__branch_id=branch,booking_segment__isnull=True).select_related('room_type').order_by('name','pk'))
        reservations=bounded(Reservation.objects.filter(branch_id=branch,status__in=('reserved','checked_in')).select_related('customer','room','rate_agreement').order_by('arrival_date','pk'))
        folios=bounded(GuestFolio.objects.filter(branch_id=branch,reservation__branch_id=branch,status='open').select_related('reservation__customer').order_by('pk'))
        data=dict(room_types=[dict(id=str(r.pk),name=r.name) for r in RoomType.objects.filter(branch_id=branch,is_active=True).order_by('name')],
            plans=[dict(id=str(r.pk),room_type=str(r.room_type_id),name=r.name+' · '+r.room_type.name,gross=str(r.gross),tax_rate=str(r.tax_rate),valid_from=r.valid_from.isoformat(),valid_to=r.valid_to.isoformat(),active=r.active) for r in plans],
            reservations=[dict(id=str(r.pk),room_type=str(r.room.room_type_id) if r.room_id else None,room=r.room.number if r.room_id else None,status=r.status,name=r.reference+' · '+r.customer.name,arrival=r.arrival_date.isoformat(),departure=r.departure_date.isoformat(),rate=contracted_rate_summary(r)['agreed_rate'],**contracted_rate_summary(r)) for r in reservations],
            folios=[folio_summary(r) for r in folios])
        from .models import GuestCheckout
        data['departures']=[dict(id=str(c.pk),room=c.room_number,closed_at=c.closed_at.isoformat(),statement=c.snapshot) for c in GuestCheckout.objects.filter(folio__branch_id=branch).order_by('-closed_at')[:100]]
        result=Response(data);result['Cache-Control']='no-store';return result
    @transaction.atomic
    def post(self,request):
        emp=scope(request);branch=emp.branch_id
        from .folio_settlement import SettleInput, CheckoutInput, settle, checkout
        if request.data.get('action')=='settle':
            row=settle(request,emp,fields(SettleInput,request))
            return Response({'id':str(row.pk)},status=201)
        if request.data.get('action')=='checkout':
            row=checkout(request,emp,fields(CheckoutInput,request))
            return Response({'id':str(row.pk),'statement':row.snapshot},status=201)
        if not request.user.groups.filter(name='Financial Manager').exists():
            raise PermissionDenied('Financial Manager required to configure or prepare charges.')
        Branch.objects.select_for_update().get(pk=branch)
        action=request.data.get('action')
        if action=='rate':
            v=fields(RateInput,request)
            rt=get(RoomType.objects.filter(branch_id=branch,is_active=True),v.pop('room_type'))
            if v['valid_to']<v['valid_from']:raise ValidationError('Rate validity dates are reversed.')
            row=RoomRatePlan.objects.create(room_type=rt,created_by=emp,**v)
        elif action=='agree':
            v=fields(AgreementInput,request)
            r=get(Reservation.objects.select_for_update().filter(branch_id=branch,status__in=('reserved','checked_in')),v['reservation'])
            plan=get(RoomRatePlan.objects.filter(room_type__branch_id=branch,active=True,booking_segment__isnull=True),v['plan'])
            if not r.room_id or r.room.room_type_id!=plan.room_type_id or not plan.valid_from<=r.arrival_date or plan.valid_to<r.departure_date-timedelta(days=1):
                raise ValidationError('Choose a rate for the booked room type covering the entire stay.')
            if StayRateAgreement.objects.filter(reservation=r).exists():raise ValidationError('Stay rate already agreed; historical pricing is immutable.')
            row=StayRateAgreement.objects.create(reservation=r,plan=plan,plan_name=plan.name,gross=plan.gross,tax_rate=plan.tax_rate,evidence=v['evidence'],agreed_by=emp)
        elif action=='night':
            v=fields(NightInput,request)
            folio=get(GuestFolio.objects.select_for_update().filter(branch_id=branch,status='open',reservation__branch_id=branch,reservation__status='checked_in'),v['folio'])
            agreement=StayRateAgreement.objects.filter(reservation=folio.reservation).first()
            if not agreement:raise ValidationError('Record an agreed stay rate first.')
            if v['through']>=timezone.localdate():raise ValidationError('Only completed nights before today may be charged.')
            existing=set(folio.accommodation_nights.values_list('night',flat=True))
            nights=[d for d in actual_nights(folio.reservation) if d<=v['through'] and d not in existing]
            if not nights:return Response({'created':0})
            if len(nights)>366:raise ValidationError('Prepare at most 366 nights at once.')
            opening=LedgerJournal.objects.filter(branch_id=branch,is_opening=True,status='posted').first()
            if not opening or min(nights)<=opening.business_date:raise ValidationError('A verified posted opening balance must precede each night.')
            from apps.finance.operational_mapping import resolved_account
            ar=account(branch,resolved_account(branch,'accommodation','receivable',v['receivable']),'asset');rev=account(branch,resolved_account(branch,'accommodation','revenue',v['revenue']),'revenue')
            from apps.front_office_booking.pricing import contracted_night
            try:nightly_rates=[(night,*contracted_night(agreement,night)) for night in nights]
            except DjangoValidationError as exc:raise ValidationError(exc.messages) from exc
            tax_account=account(branch,resolved_account(branch,'accommodation','tax',v['tax_account']),'liability') if any(split_tax(gross,rate)[1] for _,gross,rate in nightly_rates) else None
            for night,gross,rate in nightly_rates:
                net,tax=split_tax(gross,rate)
                lines=[(ar.code,gross,ZERO),(rev.code,ZERO,net)]
                if tax:lines.append((tax_account.code,ZERO,tax))
                try:
                    journal=prepare_journal(actor=request.user,branch_id=branch,source_key=f'pms-night:{folio.pk}:{night}',business_date=night,evidence=f'{folio.reservation.reference} · {agreement.plan_name} · {night} · {agreement.evidence}',lines=lines)
                except DjangoValidationError as exc:raise ValidationError(exc.messages) from exc
                AccommodationNight.objects.create(folio=folio,agreement=agreement,night=night,gross=gross,net=net,tax=tax,journal=journal)
            return Response({'created':len(nights)},status=201)
        else:raise ValidationError('Unknown billing action.')
        return Response({'id':str(row.pk)},status=201)
