from datetime import datetime, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo
import uuid

import pytest
from django.core.management import call_command
from django.test import override_settings
from apps.audit_logs.models import AuditLog
from apps.materials_control.models import OutletAssignment
from apps.notifications.models import Notification
from apps.sales.models import RetailTill, RetailCashSale, RetailTradingHours
from apps.sales.retail_till_control import notify_for_employee
from .test_hospitality_api import operational_context

ROOT = '/api/v1/retail-checkout/'
CONTROL = '/api/v1/retail-till-control/'
TZ = ZoneInfo('Africa/Kampala')
DAY = datetime(2026,12,23,8,0,tzinfo=TZ)


@pytest.mark.django_db
@override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview', AXIS_RETAIL_CASH_PILOT=True, TIME_ZONE='Africa/Kampala')
def test_trading_cutoff_physical_count_supervision_and_scope(operational_context):
    c = operational_context
    gm, manager = c['staff']('General Manager','cutoff-gm',c['a'])
    fm, finance = c['staff']('Financial Manager','cutoff-finance',c['a'])
    cc, controller = c['staff']('Cost Controller','cutoff-cc',c['a'])
    cashier, emp = c['staff']('Cashier','cutoff-cashier',c['a'])
    other, other_manager = c['staff']('General Manager','cutoff-other-gm',c['b'])
    OutletAssignment.objects.create(employee=emp,outlet=c['outlet_a'],is_active=True)
    store = str(c['outlet_a'].pk)
    settings = dict(store=store,enabled=True,opens_at='08:00',closes_at='22:00')
    opening = dict(store=store,opening_float='2000000')
    with patch('django.utils.timezone.now',return_value=DAY-timedelta(minutes=1)):
        assert cashier.get(CONTROL).status_code==403
        assert cc.post(CONTROL,settings,format='json').status_code==403
        assert fm.post(CONTROL,settings,format='json').status_code==403
        assert gm.post(CONTROL,dict(settings,store=str(c['outlet_b'].pk)),format='json').status_code==404
        assert gm.post(CONTROL,dict(settings,opens_at='22:00',closes_at='08:00'),format='json').status_code==400
        assert gm.post(CONTROL,settings,format='json').status_code==200
        assert cashier.post(ROOT+'tills/',opening,format='json').status_code==400
    with patch('django.utils.timezone.now',return_value=DAY):
        r=cashier.post(ROOT+'tills/',opening,format='json')
        assert r.status_code==201,r.data
        id=r.data['id']
        assert r.data['trading_state']=='open'
        assert datetime.fromisoformat(r.data['cutoff_at'])==DAY.replace(hour=22)
        assert r.data['closing_count'] is None
        assert gm.post(CONTROL,dict(settings,closes_at='23:00'),format='json').status_code==200
        assert cashier.get(ROOT+'tills/').data['tills'][0]['cutoff_at']==r.data['cutoff_at']
        assert gm.post(CONTROL+id+'/supervisor-close/',dict(closing_count='2000000',confirmed=True,note='Independent till count'),format='json').status_code==400
    with patch('django.utils.timezone.now',return_value=DAY.replace(hour=21,minute=30)):
        assert cashier.get(ROOT+'tills/').data['tills'][0]['trading_state']=='closing_soon'
        assert notify_for_employee(emp)==1
        assert notify_for_employee(emp)==1
        assert Notification.objects.filter(employee=emp,deduplication_key__endswith=':reminder').count()==1
    with patch('django.utils.timezone.now',return_value=DAY.replace(hour=22)):
        row=cashier.get(ROOT+'tills/').data['tills'][0]
        assert row['trading_state']=='awaiting_reconciliation' and row['status']=='open'
        assert row['closing_count'] is None and row['variance'] is None
        assert RetailTill.objects.get(pk=id).closed_at is None
        bad_sale=dict(store=store,till=id,lines=[dict(offer=str(uuid.uuid4()),quantity='1')],request_key=str(uuid.uuid4()),fingerprint='0'*64,tendered='1000',confirmed=True)
        refused=cashier.post(ROOT+'cash/',bad_sale,format='json')
        assert refused.status_code==400 and 'Trading cutoff reached' in str(refused.data)
        assert not RetailCashSale.objects.exists()
        assert other.get(CONTROL).data['tills']==[]
        data=gm.get(CONTROL).data
        assert data['tills'][0]['trading_state']=='awaiting_reconciliation'
        call_command('sync_retail_till_notifications',stdout=StringIO())
        call_command('sync_retail_till_notifications',stdout=StringIO())
        assert Notification.objects.filter(employee=manager,deduplication_key__endswith=':overdue').count()==1
        assert Notification.objects.filter(employee=finance,deduplication_key__endswith=':overdue').count()==1
        assert not Notification.objects.filter(employee=other_manager,deduplication_key__endswith=':overdue').exists()
    with patch('django.utils.timezone.now',return_value=DAY+timedelta(days=1)):
        assert cashier.post(ROOT+'tills/',opening,format='json').status_code==400
        assert cashier.post(ROOT+'tills/'+id+'/close/',{},format='json').status_code==400
        assert other.post(CONTROL+id+'/supervisor-close/',dict(closing_count='1999000',confirmed=True,note='Independent count verified'),format='json').status_code==404
        assert gm.post(CONTROL+id+'/supervisor-close/',dict(closing_count='1999000',confirmed=False,note='Independent count verified'),format='json').status_code==400
        payload=dict(closing_count='1999000',confirmed=True,note='Cash physically counted with witness')
        closed=gm.post(CONTROL+id+'/supervisor-close/',payload,format='json')
        assert closed.status_code==200,closed.data
        assert closed.data['variance_review_pending']
        assert Decimal(closed.data['variance'])==Decimal('-1000')
        assert gm.post(CONTROL+id+'/supervisor-close/',payload,format='json').status_code==200
        assert RetailTill.objects.get(pk=id).closing_count==Decimal('1999000')
        assert cashier.post(ROOT+'tills/'+id+'/close/',dict(closing_count='2000000'),format='json').status_code==400
        assert cashier.post(ROOT+'tills/',opening,format='json').status_code==400
        assert gm.post(CONTROL+id+'/variance-review/',dict(note='Cannot self approve variance'),format='json').status_code==403
        assert cc.post(CONTROL+id+'/variance-review/',dict(note='Cost control cannot resolve'),format='json').status_code==403
        assert fm.post(CONTROL+id+'/variance-review/',dict(note='Verified shortage and recorded follow-up'),format='json').status_code==200
        assert cashier.post(ROOT+'tills/',opening,format='json').status_code==201
        assert AuditLog.objects.filter(action='retail_till_closed',entity_id=id).count()==1
        assert AuditLog.objects.filter(action='retail_till_variance_reviewed',entity_id=id).count()==1
        assert RetailTill.objects.get(pk=id).closing_variance==Decimal('-1000')
        assert len(gm.get(CONTROL).data['recent_closed'])==1


@pytest.mark.django_db
@override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview', AXIS_RETAIL_CASH_PILOT=True)
def test_unconfigured_legacy_till_overdue_without_fabricated_count(operational_context):
    c=operational_context
    cashier,emp=c['staff']('Cashier','cutoff-old',c['a'])
    OutletAssignment.objects.create(employee=emp,outlet=c['outlet_a'],is_active=True)
    till=RetailTill.objects.create(store=c['outlet_a'],cashier=emp,business_date=DAY.date(),opening_float=500)
    with patch('django.utils.timezone.now',return_value=DAY+timedelta(days=5)):
        row=cashier.get(ROOT+'tills/').data['tills'][0]
        assert row['status']=='open' and row['trading_state']=='awaiting_reconciliation' and row['closing_count'] is None
        assert cashier.post(ROOT+'tills/'+str(till.pk)+'/close/',{'closing_count':'500'},format='json').status_code==200
        assert RetailTill.objects.get(pk=till.pk).closing_variance==0
        assert not RetailTradingHours.objects.exists()
