from datetime import timedelta
from decimal import Decimal as D
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,OperationalAccountMapping
from apps.finance.ledger_service import approve_journal,post_journal
from apps.finance.models import CashFlow,PaymentMethod
from apps.hospitality.models import CashierSession,POSCheck,POSOrderLine,POSElectronicReceipt,POSCashReceipt
from apps.hospitality.till_reconciliation import till_summary
from apps.inventory.models import Category,Item,InventoryBalance,InventoryBatch,StockLedger
from apps.materials_control.models import FiscalPeriod,OutletAssignment,Recipe,RecipeIngredient
from .test_hospitality_api import operational_context

from unittest.mock import patch
from apps.hospitality.models import POSProviderAttempt
from apps.hospitality.momo_client import ProviderError

@pytest.mark.django_db(transaction=True)
def test_momo_durable_request_verified_status_and_settlement(operational_context):
    channel='mobile_money';mixed=False
    c=operational_context;branch=c['a'];outlet=c['outlet_a'];today=timezone.localdate()
    cashier,employee=c['staff']('Cashier','electronic-cashier',branch)
    fm,finance=c['staff']('Financial Manager','electronic-finance',branch)
    gm,manager=c['staff']('General Manager','electronic-manager',branch)
    OutletAssignment.objects.create(employee=employee,outlet=outlet,is_active=True)
    item=Item.objects.create(category=Category.objects.create(name='Electronic stock'),name='Drink',unit='piece',reorder_level=0)
    bal=InventoryBalance.objects.create(item=item,store=outlet,quantity_in_stock=10,weighted_average_cost=2000)
    batch=InventoryBatch.objects.create(item=item,store=outlet,quantity=10,remaining_quantity=10,unit_cost=2000)
    recipe=Recipe.objects.create(name='Electronic menu',outlet=outlet,yield_quantity=1,target_food_cost_percent=30,selling_price=11800)
    RecipeIngredient.objects.create(recipe=recipe,item=item,quantity=D('1'));recipe.publish(employee.user)
    check=POSCheck.objects.create(branch=branch,outlet=outlet,reference='ELECTRONIC-RECEIPT',opened_by=c['bar_person'])
    POSOrderLine.objects.create(pos_check=check,recipe=recipe,client_reference='electronic-line',item_name_snapshot=recipe.name,quantity=1,unit_price_snapshot=11800,line_total=11800,entered_by=c['bar_person'])
    session=CashierSession.objects.create(branch=branch,outlet=outlet,cashier=employee,opened_at=timezone.now(),opening_float=5000)
    period=FiscalPeriod.objects.create(branch=branch,name='Electronic test',start_date=today-timedelta(days=2),end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=branch,period=period,source_key='opening-electronic',business_date=today-timedelta(days=1),evidence='Verified opening fixture',is_opening=True,status='posted',prepared_by=finance.user)
    for code,kind,cash in [('cash','asset',True),('clear','asset',False),('rev','revenue',False),('tax','liability',False),('inv','asset',False),('cogs','expense',False)]:
        LedgerAccount.objects.create(branch=branch,code=code,name=code,kind=kind,is_cash=cash,report_group=code)
    PaymentMethod.objects.create(name='Mixed exact cash')
    cfg={str(outlet.pk):dict(cash_payment_method='Mixed exact cash',enabled=True,native_only=True,tax_inclusive=True,recipe_tax_rates={str(recipe.pk):'18'},accounts={'cash':'cash','revenue':'rev','tax':'tax','inventory':'inv','cogs':'cogs'},electronic_settlement={'enabled':True,'statement_matching_approved':True,'channels':[channel],'mixed_cash_enabled':True})}
    url=f'/api/v1/hospitality-pos-checks/{check.pk}/'
    OperationalAccountMapping.objects.create(branch=branch,outlet=outlet,profile='pos_mobile_money',accounts={'clearing':'clear'},status='approved',prepared_by=finance.user,reviewed_by=manager.user,evidence='Approved mobile money clearing')
    settings=dict(POS_CASH_SETTLEMENT_CONFIG=cfg,POS_ELECTRONIC_EVIDENCE_OUTLETS=str(outlet.pk),POS_MOMO_ENABLED=True,POS_MOMO_BRANCH=str(branch.pk),POS_MOMO_OUTLETS=str(outlet.pk),POS_MOMO_BASE_URL='https://momoprod.mtn.com',POS_MOMO_API_USER='fixture-user',POS_MOMO_API_KEY='fixture-key',POS_MOMO_SUBSCRIPTION_KEY='fixture-subscription')
    with override_settings(**settings),patch('apps.hospitality.momo_client.MTNClient.request') as send,patch('apps.hospitality.momo_client.MTNClient.status') as status:
        fp=cashier.get(url+'bill-preview/').data['bill_fingerprint']
        payload=dict(phone='0772123456',bill_fingerprint=fp,confirmed=True)
        with override_settings(POS_MOMO_ENABLED=False):
            assert cashier.post(url+'momo-request/',payload,format='json').status_code==400
        with override_settings(POS_MOMO_BASE_URL='https://sandbox.momodeveloper.mtn.com'):
            assert cashier.post(url+'momo-request/',payload,format='json').status_code==400
        assert cashier.post(url+'momo-request/',dict(payload,confirmed=False),format='json').status_code==400
        send.assert_not_called()
        # Ambiguous dispatch response persists the hold, never auto-resends.
        send.side_effect=ProviderError('timeout')
        result=cashier.post(url+'momo-request/',payload,format='json')
        assert result.status_code==201,result.data
        assert result.data['provider_status']=='unknown'
        attempt=POSProviderAttempt.objects.get(pk=result.data['provider_request'])
        assert attempt.payer_hint=='3456'
        assert cashier.post(url+'momo-request/',payload,format='json').status_code==400
        send.assert_called_once()
        review=f"/api/v1/financial-reports/electronic-evidence/{attempt.evidence_id}/review/"
        for decision in ('matched','rejected'):
            assert fm.post(review,dict(decision=decision,note='Independent review attempt'),format='json').status_code==400
        assert cashier.post(url+'settle-cash/',dict(amount='11800',bill_fingerprint=fp),format='json').status_code==400
        verified=dict(externalId=str(attempt.pk),currency='UGX',amount='11800',payer={'partyIdType':'MSISDN','partyId':'256772123456'},status='SUCCESSFUL',financialTransactionId='MOMO-FIXTURE-001')
        status.return_value=dict(verified,amount='1')
        poll=dict(attempt=str(attempt.pk))
        assert cashier.post(url+'momo-status/',poll,format='json').data['provider_status']=='mismatch'
        POSProviderAttempt.objects.filter(pk=attempt.pk).update(last_checked_at=None)
        status.return_value=verified
        assert cashier.post(url+'momo-status/',poll,format='json').data['provider_status']=='successful'
        assert not POSElectronicReceipt.objects.exists()
        bal.refresh_from_db();assert bal.quantity_in_stock==10
        assert fm.post(review,dict(decision='matched',note='Independent verified statement'),format='json').status_code==200
        receipt=cashier.post(url+'settle-electronic/',dict(evidence=str(attempt.evidence_id),bill_fingerprint=fp),format='json')
        assert receipt.status_code==201,receipt.data
        assert receipt.data['reference']=='MOMO-FIXTURE-001'
        bal.refresh_from_db();assert bal.quantity_in_stock==9
        # Authenticated failure on a different bill releases that bill only.
        extra=POSCheck.objects.create(branch=branch,outlet=outlet,reference='FAILED-MOMO',opened_by=c['bar_person'])
        POSOrderLine.objects.create(pos_check=extra,recipe=recipe,client_reference='failed-momo-line',item_name_snapshot=recipe.name,quantity=1,unit_price_snapshot=11800,line_total=11800,entered_by=c['bar_person'])
        ep=f'/api/v1/hospitality-pos-checks/{extra.pk}/'
        fp2=cashier.get(ep+'bill-preview/').data['bill_fingerprint']
        send.side_effect=None
        req=cashier.post(ep+'momo-request/',dict(payload,bill_fingerprint=fp2),format='json')
        assert req.status_code==201,req.data
        status.return_value=dict(verified,externalId=req.data['provider_request'],status='FAILED',financialTransactionId='')
        failed=cashier.post(ep+'momo-status/',dict(attempt=req.data['provider_request']),format='json')
        assert failed.status_code==200 and failed.data['provider_status']=='failed' and failed.data['status']=='rejected'
        assert not cashier.get(ep+'bill-preview/').data['electronic_hold']
