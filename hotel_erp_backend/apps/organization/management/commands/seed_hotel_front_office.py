"""Isolated, synthetic accommodation, guest checkout and housekeeping history."""
import json
import random
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.management.commands.provision_hotel_staff import ACTION as STAFF_ACTION, PREFIX as STAFF_PREFIX, ROLES
from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine, OperationalAccountMapping
from apps.finance.ledger_service import approve_journal, post_journal
from apps.front_office_booking.models import BookingGroup, BookingRate
from apps.hospitality.accommodation_billing import AccommodationBilling
from apps.hospitality.housekeeping import CHECKLIST, HousekeepingCentre
from apps.hospitality.models import (AccommodationNight, FolioSettlement, GuestCheckout, GuestFolio, HotelNightAudit,
    HousekeepingTask, PropertyGuest, Reservation, Room, RoomType, RoomRatePlan)
from apps.hospitality.services import register_property_guest, save_reservation, transition_reservation, open_guest_folio
from apps.materials_control.models import FiscalPeriod
from apps.organization.management.commands.bootstrap_tenant import lock_database
from apps.organization.management.commands.seed_hotel_history import ACTION as INVENTORY_ACTION
from apps.organization.tenant_binding import verified
from core.combined_workspace import branch_sector

ACTION='hotel_front_office_history_seeded'
EVIDENCE='Synthetic accommodation history for isolated evaluation; no real guest stay, banking receipt or fiscal invoice.'
ROOM_CLASSES=(('STD','Standard Double',2,118000,8),('DLX','Deluxe Double',2,177000,4),('STE','Executive Suite',3,236000,3))
GUEST_FIRST=('Amina','Daniel','Grace','Peter','Sarah','Moses','Hannah','Isaac','Ruth','David','Joy','Samuel','Rebecca','Joel','Esther','Mariam','Elijah','Lydia','Joseph','Naomi')
GUEST_LAST=('Nabirye','Kato','Namutebi','Ochieng','Kiggundu','Nakato','Okello','Namuli','Ssemanda','Achieng','Kakooza','Nsubuga','Nambala','Nabunya','Mugisha','Kisembo','Nakyewa','Byaruhanga','Kavuma','Nansubuga')
ACCOUNTS=(('htl-ar','Guest receivables','asset',False,'Current assets'),('htl-bank','Hotel bank settlement','asset',True,'Current assets'),
    ('htl-room-revenue','Accommodation revenue','revenue',False,'Room revenue'),('htl-output-tax','Modelled accommodation tax','liability',False,'Current liabilities'))
ZERO=D('0.00')


def at(day,hour,minute=0):
    return timezone.make_aware(datetime.combine(day,time(hour,minute)))


def invoke(view,user,**payload):
    request=APIRequestFactory().post('/internal-hotel-history/',payload,format='json')
    force_authenticate(request,user=user)
    response=view.as_view()(request)
    if response.status_code not in (200,201):
        raise CommandError(f'{view.__name__} {payload.get("action")} failed ({response.status_code}): {response.data}')
    return response.data


class Command(BaseCommand):
    help='Preview or generate linked isolated hotel accommodation and housekeeping history after the inventory stage.'

    def add_arguments(self,parser):
        parser.add_argument('--tenant-id',required=True)
        parser.add_argument('--branch-id',required=True)
        parser.add_argument('--arrivals-per-day',type=int,default=4)
        mode=parser.add_mutually_exclusive_group()
        mode.add_argument('--apply',action='store_true')
        mode.add_argument('--rehearse',action='store_true')
        parser.add_argument('--confirm-isolated',action='store_true')
        parser.add_argument('--confirm-synthetic',action='store_true')

    def handle(self,*args,**options):
        try:
            tenant,branch_id=uuid.UUID(options['tenant_id']),uuid.UUID(options['branch_id'])
        except (TypeError,ValueError) as error:
            raise CommandError('Valid tenant and branch UUIDs required.') from error
        if getattr(settings,'AXIS_DEPLOYMENT_PROFILE','')!='combined' or not 1<=options['arrivals_per_day']<=6:
            raise CommandError('Combined deployment and 1–6 arrivals per day required.')
        write=options['apply'] or options['rehearse']
        if write and not (options['confirm_isolated'] and options['confirm_synthetic']):
            raise CommandError('Explicit isolated and synthetic confirmations required.')
        real_now=timezone.now; original_save=AuditLog.save
        def audited_save(entry,*save_args,**save_kwargs):
            entry.metadata={**entry.metadata,'synthetic':True,'historical_business_time':timezone.now().isoformat()}
            with patch('django.utils.timezone.now',real_now):
                return original_save(entry,*save_args,**save_kwargs)
        with transaction.atomic():
            if write: lock_database()
            marker=verified()
            if marker.tenant_id!=tenant or branch_sector(branch_id)!='hospitality':
                raise CommandError('Tenant mismatch or target is not a registered hospitality branch.')
            branches=Branch.objects.filter(pk=branch_id,hotel_id=marker.initial_company_id,is_active=True)
            branch=(branches.select_for_update() if write else branches).first()
            if not branch or branch.name!='Hotel' or branch.hotel.currency!='UGX':
                raise CommandError('Expected an active UGX Hotel branch.')
            if AuditLog.objects.filter(action=ACTION,entity_id=str(branch.pk),metadata__synthetic=True).exists():
                self.stdout.write('Hotel accommodation history already exists; nothing changed.')
                return
            history=AuditLog.objects.filter(action=INVENTORY_ACTION,entity_id=str(branch.pk),metadata__synthetic=True).first()
            if not history:raise CommandError('Complete the reconciled Hotel inventory history import first.')
            start=date.fromisoformat(history.metadata['start']);end=date.fromisoformat(history.metadata['end'])
            if not start<end<timezone.localdate() or (end-start).days>=90:
                raise CommandError('Inventory history dates are invalid for this stage.')
            self.check_empty(branch,start,end)
            users=self.actors(branch)
            plan={'branch':branch.name,'start':str(start),'end':str(end),'rooms':sum(c[4] for c in ROOM_CLASSES),
                  'base_arrivals_per_day':options['arrivals_per_day'],'synthetic':True}
            if not write:
                self.stdout.write(json.dumps({'preview_only':True,**plan},indent=2));return
            with patch.object(AuditLog,'save',audited_save),override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
                result=self.populate(branch,users,start,end,options['arrivals_per_day'],plan)
            record_audit(action=ACTION,entity_type='departments.Branch',entity_id=str(branch.pk),metadata=result,actor=users['manager'])
            if options['rehearse']:transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS('HOTEL ACCOMMODATION REHEARSAL PASSED (ROLLED BACK)' if options['rehearse'] else 'HOTEL ACCOMMODATION HISTORY CREATED AND RECONCILED'))
        self.stdout.write(json.dumps(result,indent=2))

    def check_empty(self,branch,start,end):
        queries=[Room.objects.filter(branch=branch),RoomType.objects.filter(branch=branch),Reservation.objects.filter(branch=branch),
            PropertyGuest.objects.filter(branch=branch),GuestFolio.objects.filter(branch=branch),HotelNightAudit.objects.filter(branch=branch),
            BookingGroup.objects.filter(branch=branch),BookingRate.objects.filter(branch=branch),
            LedgerAccount.objects.filter(branch=branch,code__in=[x[0] for x in ACCOUNTS]),
            OperationalAccountMapping.objects.filter(branch=branch,profile='accommodation')]
        if any(q.exists() for q in queries):raise CommandError('Existing front-office records or reserved accounts detected; nothing changed.')
        if LedgerJournal.objects.filter(branch=branch,is_opening=True,status='posted',business_date__lt=start).count()!=1:
            raise CommandError('The historical posted opening journal is required.')
        periods=FiscalPeriod.objects.filter(branch=branch,start_date__lte=start,end_date__gte=end,status=FiscalPeriod.STATUS_OPEN)
        if periods.count()!=1:raise CommandError('Exactly one open historical fiscal period required.')

    def actors(self,branch):
        users={}
        for key in ('manager','finance','receptionist','housekeeping','housekeeper'):
            user=get_user_model().objects.filter(username=STAFF_PREFIX+key,is_active=True,is_superuser=False).first()
            e=getattr(user,'employee_profile',None)
            if (not e or not e.is_active or e.branch_id!=branch.pk or not user.groups.filter(name=ROLES[key][0]).exists()
                or not AuditLog.objects.filter(action=STAFF_ACTION,entity_id=str(user.pk),metadata__branch=str(branch.pk)).exists()):
                raise CommandError('Provision the Hotel staff account '+STAFF_PREFIX+key+' first.')
            users[key]=user
        if not all(users['receptionist'].has_perm(p) for p in ('hospitality.change_reservation','hospitality.add_guestfolio')):
            raise CommandError('Receptionist role permissions are incomplete.')
        return users

    def post(self,branch,users,journal_id):
        approve_journal(actor=users['manager'],branch_id=branch.pk,journal_id=journal_id)
        post_journal(actor=users['finance'],branch_id=branch.pk,journal_id=journal_id)

    def populate(self,branch,users,start,end,daily,plan):
        rng=random.Random(20261228); rooms=[]; rates={}; room_number=100
        with patch('django.utils.timezone.now',return_value=at(start,7)):
            for code,name,capacity,gross,count in ROOM_CLASSES:
                rt=RoomType.objects.create(branch=branch,code=code,name=name,capacity=capacity,created_by=users['manager'])
                result=invoke(AccommodationBilling,users['finance'],action='rate',room_type=str(rt.pk),name=name+' – Room only',
                    gross=str(gross),tax_rate='18.00',valid_from=str(start),valid_to=str(end+timedelta(days=30)))
                rates[rt.pk]=result['id']
                for _ in range(count):
                    room_number+=1
                    rooms.append(Room.objects.create(branch=branch,room_type=rt,number=str(room_number),floor=str(room_number//100),
                        housekeeping_status='inspected',created_by=users['manager']))
            for code,name,kind,cash,group in ACCOUNTS:
                LedgerAccount.objects.create(branch=branch,code=code,name=name,kind=kind,is_cash=cash,report_group=group)
        departures=defaultdict(list); occupied=set(); booking_count=0
        for offset in range((end-start).days+1):
            day=start+timedelta(days=offset)
            for res,folio in departures.pop(day,[]):
                with patch('django.utils.timezone.now',return_value=at(day,9)):
                    self.depart(branch,users,res,folio,day)
                    occupied.remove(res.room_id)
            if day<end:
                free=[r for r in rooms if r.pk not in occupied]
                number=min(len(free),daily+(1 if day.weekday()>=5 else 0))
                for room in rng.sample(free,number):
                    booking_count+=1
                    stay=min(rng.choice((1,1,2,2,3)),(end-day).days)
                    depart=day+timedelta(days=stay)
                    with patch('django.utils.timezone.now',return_value=at(day,14)):
                        # Fictional names; no real contact or identification information is generated.
                        index=booking_count-1
                        guest=register_property_guest(users['receptionist'],GUEST_FIRST[index%len(GUEST_FIRST)]+' '+GUEST_LAST[(index//len(GUEST_FIRST))%len(GUEST_LAST)],nationality='Ugandan')
                        guest.customer.notes=EVIDENCE;guest.customer.save(update_fields=('notes','updated_at'))
                        res=save_reservation(dict(branch=branch,customer=guest.customer,room=room,reference=f'HTL-RSV-{booking_count:05d}',
                            arrival_date=day,departure_date=depart,adults=rng.randint(1,room.room_type.capacity),children=0,notes=EVIDENCE,
                            created_by=users['receptionist']),users['receptionist'])
                        invoke(AccommodationBilling,users['finance'],action='agree',reservation=str(res.pk),plan=rates[room.room_type_id],evidence=EVIDENCE)
                        res=transition_reservation(users['receptionist'],res,'check-in')
                        folio=open_guest_folio(users['receptionist'],res)
                        departures[depart].append((res,folio));occupied.add(room.pk)
            if (offset+1)%10==0:self.stdout.write(f'Prepared {offset+1} days ({booking_count} stays); not yet committed.')
        if departures or occupied:raise CommandError('Unexpected open historical stays.')
        return self.reconcile(branch,plan,booking_count)

    def depart(self,branch,users,res,folio,day):
        invoke(AccommodationBilling,users['finance'],action='night',folio=str(folio.pk),through=str(day-timedelta(days=1)),
            receivable='htl-ar',revenue='htl-room-revenue',tax_account='htl-output-tax')
        for night in AccommodationNight.objects.filter(folio=folio).order_by('night'):
            self.post(branch,users,night.journal_id)
            row=invoke(AccommodationBilling,users['finance'],action='settle',folio=str(folio.pk),target=str(night.pk),target_kind='night',
                amount=str(night.gross),reference='HTL-SYN-'+night.pk.hex,bank_account='htl-bank',verified=True,evidence=EVIDENCE)
            self.post(branch,users,FolioSettlement.objects.get(pk=row['id']).journal_id)
        invoke(AccommodationBilling,users['receptionist'],action='checkout',folio=str(folio.pk),note=EVIDENCE)
        task=HousekeepingTask.objects.get(room_id=res.room_id,status='unassigned')
        invoke(HousekeepingCentre,users['housekeeping'],action='assign',task=str(task.pk),employee=str(users['housekeeper'].employee_profile.pk),note=EVIDENCE)
        for action in ('start','complete'):
            invoke(HousekeepingCentre,users['housekeeper'],action=action,task=str(task.pk),note=EVIDENCE)
        invoke(HousekeepingCentre,users['housekeeping'],action='inspect',task=str(task.pk),note=EVIDENCE,checklist={key:True for key in CHECKLIST})

    def reconcile(self,branch,plan,booking_count):
        nights=AccommodationNight.objects.filter(folio__branch=branch)
        settlements=FolioSettlement.objects.filter(branch=branch)
        totals=nights.aggregate(gross=Sum('gross'),net=Sum('net'),tax=Sum('tax'))
        gross,net,tax=(totals[k] or ZERO for k in ('gross','net','tax'))
        if (not booking_count or gross!=net+tax or nights.exclude(journal__status='posted').exists()
            or settlements.exclude(journal__status='posted').exists() or settlements.aggregate(v=Sum('amount'))['v']!=gross
            or GuestCheckout.objects.filter(folio__branch=branch).count()!=booking_count
            or GuestFolio.objects.filter(branch=branch).exclude(status='closed').exists()
            or Reservation.objects.filter(branch=branch).exclude(status='checked_out').exists()
            or HousekeepingTask.objects.filter(room__branch=branch,status='inspected').count()!=booking_count):
            raise CommandError('Historical folio or housekeeping reconciliation failed.')
        gl=defaultdict(lambda:ZERO)
        for row in LedgerLine.objects.filter(journal__branch=branch,journal__status='posted').values('account__code').annotate(d=Sum('debit'),c=Sum('credit')):
            gl[row['account__code']]=row['d']-row['c']
        if sum(gl.values(),ZERO)!=ZERO or gl['htl-ar']!=ZERO or gl['htl-bank']!=gross or gl['htl-room-revenue']!=-net or gl['htl-output-tax']!=-tax:
            raise CommandError('Historical accommodation ledger reconciliation failed.')
        return {**plan,'reservations':booking_count,'completed_nights':nights.count(),'checkouts':booking_count,
            'housekeeping_inspections':booking_count,'gross_ugx':str(gross),'revenue_ugx':str(net),'modelled_tax_ugx':str(tax),
            'synthetic_settlements_ugx':str(gross),'night_audit_closed':False}
