from datetime import timedelta
from decimal import Decimal
import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.ledger_service import prepare_journal,approve_journal,post_journal
from apps.hospitality.models import HotelNightAudit,Reservation,GuestFolio,AccommodationNight
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_night_audit_requires_posted_charges_independent_approval_and_locks_date(operational_context):
    c=operational_context
    fm,finance=c['staff']('Financial Manager','night-finance',c['a'])
    gm,manager=c['staff']('General Manager','night-manager',c['a'])
    other,_=c['staff']('General Manager','night-other',c['b'])
    branch=c['a'];today=timezone.localdate();day=today-timedelta(days=1)
    period=FiscalPeriod.objects.create(branch=branch,name='Night audit period',start_date=day-timedelta(days=5),end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=branch,period=period,source_key='night-opening',business_date=day-timedelta(days=1),evidence='Verified opening fixture',status='posted',is_opening=True,prepared_by=finance.user)
    for code,kind in [('ar','asset'),('room','revenue'),('tax','liability')]:
        LedgerAccount.objects.create(branch=branch,code=code,name=code,kind=kind,report_group=code)
    root='/api/v1/hospitality-night-audit/'
    billing='/api/v1/hospitality-accommodation-billing/'
    def send(client,**payload):return client.post(root,payload,format='json')
    assert c['bartender'].get(root).status_code==403
    assert c['front'].get(root).status_code==403
    assert fm.get(root).data['report']['business_date']==day.isoformat()
    r=Reservation.objects.create(branch=branch,customer=c['guest'],room=c['room_a'],reference='AUDIT-STAY',
        arrival_date=day,departure_date=today+timedelta(days=1),status='checked_in',checked_in_at=timezone.now()-timedelta(days=1),checked_in_by=c['front_person'])
    folio=GuestFolio.objects.create(branch=branch,reservation=r,opened_by=c['front_person'])
    report=fm.get(root).data['report']
    assert report['inhouse_count']==1 and not report['can_submit']
    payload=dict(action='submit',business_date=day.isoformat(),fingerprint=report['fingerprint'],evidence='Completed reconciliation evidence')
    assert send(fm,**payload).status_code==400
    rate=fm.post(billing,dict(action='rate',room_type=str(c['rt_a'].pk),name='Standard',gross='118000',tax_rate='18',valid_from=day.isoformat(),valid_to=(today+timedelta(days=1)).isoformat()),format='json')
    assert rate.status_code==201,rate.data
    assert fm.post(billing,dict(action='agree',reservation=str(r.pk),plan=rate.data['id'],evidence='Approved contracted room rate'),format='json').status_code==201
    result=fm.post(billing,dict(action='night',folio=str(folio.pk),through=day.isoformat(),receivable='ar',revenue='room',tax_account='tax'),format='json')
    assert result.status_code==201,result.data
    assert not fm.get(root).data['report']['can_submit']
    n=AccommodationNight.objects.get(folio=folio,night=day)
    approve_journal(actor=manager.user,branch_id=branch.pk,journal_id=n.journal_id)
    post_journal(actor=finance.user,branch_id=branch.pk,journal_id=n.journal_id)
    report=fm.get(root).data['report'];assert report['can_submit'],report['blockers']
    assert Decimal(report['accommodation_net'])==100000
    assert Decimal(report['guest_receivables_at_cutoff'])==118000
    assert Decimal(report['gl_debit'])==118000
    assert Decimal(report['gl_credit'])==118000
    assert send(fm,**payload).status_code==400 # stale
    payload['fingerprint']=report['fingerprint']
    assert send(gm,**payload).status_code==403
    submitted=send(fm,**payload);assert submitted.status_code==201,submitted.data
    assert send(fm,**payload).status_code==400
    decision=dict(action='close',id=submitted.data['id'],note='Independent audit approval')
    assert send(fm,**decision).status_code==403
    assert send(other,**decision).status_code==404
    # New journal invalidates the prepared reconciliation.
    j=prepare_journal(actor=finance.user,branch_id=branch.pk,source_key='test-adjustment',business_date=day,evidence='Test adjustment',lines=[('ar',Decimal('1'),Decimal('0')),('room',Decimal('0'),Decimal('1'))])
    assert send(gm,**decision).status_code==400
    assert send(gm,**dict(decision,action='reject')).status_code==200
    approve_journal(actor=manager.user,branch_id=branch.pk,journal_id=j.pk)
    post_journal(actor=finance.user,branch_id=branch.pk,journal_id=j.pk)
    report=fm.get(root).data['report'];assert report['can_submit'],report['blockers']
    submitted=send(fm,**dict(payload,fingerprint=report['fingerprint']));assert submitted.status_code==201,submitted.data
    closed=send(gm,**dict(decision,id=submitted.data['id']));assert closed.status_code==200,closed.data
    assert HotelNightAudit.objects.filter(branch=branch,status='closed').count()==1
    assert fm.get(root).data['report']['business_date']==today.isoformat()
    saved=fm.get(root,{'business_date':day.isoformat()}).data['report']
    assert saved['status']=='closed' and saved['fingerprint']==report['fingerprint']
    with pytest.raises(ValidationError,match='Hotel business date is closed'):
        prepare_journal(actor=finance.user,branch_id=branch.pk,source_key='late',business_date=day,evidence='Late transaction',lines=[('ar',Decimal('1'),Decimal('0')),('room',Decimal('0'),Decimal('1'))])
    # Today's normal operations remain open.
    prepare_journal(actor=finance.user,branch_id=branch.pk,source_key='today',business_date=today,evidence='Today transaction',lines=[('ar',Decimal('1'),Decimal('0')),('room',Decimal('0'),Decimal('1'))])
