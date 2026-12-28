from decimal import Decimal as D
from datetime import timedelta
import uuid
from unittest.mock import patch
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.inventory.models import Category,Item,UnitOfMeasure,InventoryBalance,StockLedger
from apps.materials_control.models import OutletAssignment,FiscalPeriod
from apps.finance.models import PaymentMethod,CashFlow
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,OperationalAccountMapping
from apps.finance.ledger_service import approve_journal,post_journal
from apps.sales.models import RetailCashSale
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_retail_cash_pilot_price_stock_idempotency_and_posting(operational_context):
    c=operational_context
    cc,_=c['staff']('Cost Controller','retail-engine-cc',c['a'])
    cashier,emp=c['staff']('Cashier','retail-engine-cash',c['a'])
    gm,review=c['staff']('General Manager','retail-engine-gm',c['a'])
    fm,finance=c['staff']('Financial Manager','retail-engine-fm',c['a'])
    OutletAssignment.objects.create(employee=emp,outlet=c['outlet_a'],is_active=True)
    unit=UnitOfMeasure.objects.create(name='Retail test unit',abbreviation='RTU')
    item=Item.objects.create(category=Category.objects.create(name='Retail engine products'),name='Test product',sku='RETAIL-TEST',unit='piece',base_unit=unit,business_type='resale_revenue',reorder_level=0)
    b=InventoryBalance.objects.create(item=item,store=c['outlet_a'],quantity_in_stock=4,quantity_reserved=1,weighted_average_cost=100)
    day=timezone.localdate()
    period=FiscalPeriod.objects.create(branch=c['a'],name='Retail engine',start_date=day-timedelta(days=1),end_date=day+timedelta(days=1),status='open')
    LedgerJournal.objects.create(branch=c['a'],period=period,source_key='opening-retail-test',business_date=day-timedelta(days=1),is_opening=True,status='posted',evidence='Synthetic opening',prepared_by=finance.user)
    for code,kind,cash in [('cash','asset',True),('revenue','revenue',False),('tax','liability',False),('inventory','asset',False),('cogs','expense',False)]:
        LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,is_cash=cash,report_group='Test')
    OperationalAccountMapping.objects.create(branch=c['a'],outlet=c['outlet_a'],profile='pos_cash',accounts={k:k for k in ('cash','revenue','tax','inventory','cogs')},status='approved',prepared_by=finance.user,reviewed_by=review.user,evidence='Synthetic account mapping',review_note='Verified synthetic policy',reviewed_at=timezone.now())
    PaymentMethod.objects.create(name='Retail test cash')
    root='/api/v1/retail-checkout/'
    assert cashier.get(root+'tills/').status_code==404
    with override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview',AXIS_RETAIL_CASH_PILOT=False):
        payload=dict(store=str(c['outlet_a'].pk),item=str(item.pk),unit=str(unit.pk),barcodes=['00123'],price=dict(effective_date=str(day),retail_price='118.00',wholesale_price='106.20',wholesale_minimum='2',tax_category='standard',tax_rate='18',evidence='Synthetic price policy'))
        offer=cc.post('/api/v1/retail-catalogue/',payload,format='json')
        assert offer.status_code==201,offer.data
        basket={'store':payload['store'],'lines':[{'offer':offer.data['id'],'quantity':'1'},{'offer':offer.data['id'],'quantity':'1'}]}
        q=cashier.post(root+'quote/',basket,format='json')
        assert q.status_code==200,q.data
        assert D(q.data['gross'])==D('212.40') and D(q.data['tax'])==D('32.40')
        assert cashier.post(root+'tills/',{'store':payload['store'],'opening_float':'50'},format='json').status_code==403
        assert not RetailCashSale.objects.exists()
    with override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview',AXIS_RETAIL_CASH_PILOT=True,AXIS_RETAIL_CASH_PAYMENT_METHOD='Retail test cash'):
        till=cashier.post(root+'tills/',{'store':payload['store'],'opening_float':'50'},format='json')
        assert till.status_code==201,till.data
        key=str(uuid.uuid4())
        sale=dict(basket,till=till.data['id'],request_key=key,fingerprint=q.data['fingerprint'],tendered='300',confirmed=True)
        first=cashier.post(root+'cash/',sale,format='json')
        assert first.status_code==201,first.data
        assert cashier.post(root+'cash/',sale,format='json').status_code==200
        assert cashier.post(root+'cash/',dict(sale,tendered='400'),format='json').status_code==400
        r=RetailCashSale.objects.get()
        # The immutable receipt remains recoverable after cutoff; a new
        # request may never create another sale on the same till.
        from apps.sales.retail_till_control import deadline
        with patch('django.utils.timezone.now',return_value=deadline(r.till)):
            replay=cashier.post(root+'cash/',sale,format='json')
            assert replay.status_code==200 and replay.data['receipt_number']==first.data['receipt_number']
            denied=cashier.post(root+'cash/',dict(sale,request_key=str(uuid.uuid4())),format='json')
            assert denied.status_code==400
            assert RetailCashSale.objects.count()==1
        assert first.data['recorded_at']==timezone.localtime(r.created_at).isoformat()
        assert first.data['receipt_context']['outlet_name']==c['outlet_a'].name
        assert first.data['receipt_context']['cashier_name']
        assert first.data['identity_source']=='snapshot'
        assert first.data['tax_breakdown']==[{'category':'standard','rate':'18','net':'180.00','tax':'32.40','gross':'212.40'}]
        assert r.receipt_context==first.data['receipt_context']
        assert r.gross==D('212.40') and r.cogs==D('200.00') and r.change==D('87.60')
        b.refresh_from_db()
        assert b.quantity_in_stock==2 and b.quantity_reserved==1
        assert StockLedger.objects.filter(reference_id=r.pk).count()==1 and CashFlow.objects.filter(reference=r.receipt_number).count()==1
        assert r.journal.status=='draft'
        assert sum(l.debit for l in r.journal.lines.all())==sum(l.credit for l in r.journal.lines.all())==D('412.40')
        approve_journal(actor=review.user,branch_id=c['a'].pk,journal_id=r.journal_id)
        post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=r.journal_id)
        assert cashier.get(root+'tills/'+str(r.till_id)+'/receipts/'+key+'/').status_code==200
        history=cashier.get(root+'tills/'+str(r.till_id)+'/receipts/')
        assert history.status_code==200 and history.data['count']==1
        assert history.data['results'][0]['receipt_number']==r.receipt_number
        assert history.data['results'][0]['recorded_at']==first.data['recorded_at']
        assert history.data['results'][0]['receipt_context']==r.receipt_context
        assert history.data['results'][0]['tax_breakdown']==first.data['tax_breakdown']
        other,other_emp=c['staff']('Cashier','retail-other-cash',c['a'])
        OutletAssignment.objects.create(employee=other_emp,outlet=c['outlet_a'],is_active=True)
        assert other.get(root+'tills/'+str(r.till_id)+'/receipts/').status_code==404
        assert cashier.post(root+'quote/',basket,format='json').status_code==400
        from apps.sales.models import RetailCashReturn
        returns='/api/v1/retail-returns/'
        offer_id=r.lines[0]['offer']
        with override_settings(AXIS_RETAIL_REFUND_PILOT=True):
            payload={'sale':str(r.pk),'offer':offer_id,'request_key':str(uuid.uuid4()),'quantity':'1','disposition':'damaged','reason':'Synthetic damaged item refund'}
            first=cashier.post(returns,payload,format='json')
            assert first.status_code==201,first.data
            assert D(first.data['gross'])==D('106.20') and D(first.data['tax'])==D('16.20')
            assert cashier.post(returns,payload,format='json').status_code==200
            assert other.post(returns,payload,format='json').status_code==404
            decision=returns+first.data['id']+'/decision/'
            approval={'decision':'approved','note':'Verified damaged original item'}
            assert cashier.post(decision,approval,format='json').status_code==403
            assert gm.post(decision,approval,format='json').status_code==200
            assert cashier.post(root+'tills/'+str(r.till_id)+'/close/',{'closing_count':'262.40'},format='json').status_code==400
            pay={'confirmed':True,'note':'Confirmed physical cash refund'}
            payout=returns+first.data['id']+'/payout/'
            assert cashier.post(payout,pay,format='json').status_code==201
            assert cashier.post(payout,pay,format='json').status_code==200
            refund=RetailCashReturn.objects.get()
            approve_journal(actor=review.user,branch_id=c['a'].pk,journal_id=refund.journal_id)
            post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=refund.journal_id)
            assert cashier.post(returns,dict(payload,request_key=str(uuid.uuid4()),quantity='2'),format='json').status_code==400
            b.refresh_from_db()
            assert b.quantity_in_stock==2 and b.quantity_reserved==1
            assert StockLedger.objects.filter(reference_id=r.pk).count()==1
            with override_settings(AXIS_RETAIL_STOCK_RECOVERY=True):
                # An overdue approved but physically unpaid refund cannot
                # block till custody forever; explicit independent cancellation
                # records the original approval and does not move stock or cash.
                unpaid=cashier.post(returns,dict(payload,request_key=str(uuid.uuid4()),disposition='received'),format='json')
                assert unpaid.status_code==201
                unpaid_target=returns+unpaid.data['id']+'/'
                assert gm.post(unpaid_target+'decision/',approval,format='json').status_code==200
                cancel={'decision':'rejected','note':'Verified no physical cash was paid','no_cash_paid':True}
                assert gm.post(unpaid_target+'decision/',cancel,format='json').status_code==400
                with patch('django.utils.timezone.now',return_value=deadline(r.till)):
                    assert gm.post(unpaid_target+'decision/',{'decision':'rejected','note':'No cash evidence supplied'},format='json').status_code==400
                    assert gm.post(unpaid_target+'decision/',cancel,format='json').status_code==200
                cancelled=RetailCashReturn.objects.get(pk=unpaid.data['id'])
                assert cancelled.status=='rejected' and cancelled.journal_id is None and cancelled.cashflow_id is None
                second=cashier.post(returns,dict(payload,request_key=str(uuid.uuid4()),disposition='received'),format='json')
                assert second.status_code==201,second.data
                target=returns+second.data['id']+'/'
                assert gm.post(target+'decision/',approval,format='json').status_code==200
                assert cashier.post(target+'payout/',pay,format='json').status_code==201
                recovered=RetailCashReturn.objects.get(pk=second.data['id'])
                approve_journal(actor=review.user,branch_id=c['a'].pk,journal_id=recovered.journal_id)
                post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=recovered.journal_id)
                check={'condition':'resellable','evidence':'Sealed inspected ordinary goods'}
                assert cashier.post(target+'inspection/',check,format='json').status_code==403
                assert cc.post(target+'inspection/',check,format='json').status_code==201
                assert cc.post(target+'restore/',{},format='json').status_code==400
                assert gm.post(target+'inspection-decision/',{'decision':'approved','note':'Verified physical condition'},format='json').status_code==200
                assert cc.post(target+'restore/',{},format='json').status_code==201
                assert cc.post(target+'restore/',{},format='json').status_code==200
                recovered.refresh_from_db()
                inspection=recovered.inspection
                assert inspection.recovered_cost==D('100')
                assert inspection.movement.quantity_in==D('1')
                approve_journal(actor=review.user,branch_id=c['a'].pk,journal_id=inspection.journal_id)
                post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=inspection.journal_id)
                b.refresh_from_db()
                assert b.quantity_in_stock==3 and b.quantity_reserved==1
                close=cashier.post(root+'tills/'+str(r.till_id)+'/close/',{'closing_count':'50'},format='json')
                assert close.status_code==200 and D(close.data['variance'])==0
                assert D(close.data['registered_cash_refunds'])==D('212.40')
                report=gm.get('/api/v1/retail-performance/',{'start':str(day),'end':str(day)})
                assert report.status_code==200,report.data
                assert D(report.data['gross'])==D('212.40') and D(report.data['refunds'])==D('212.40')
                assert D(report.data['gross_profit'])==D('-100')
                assert len(report.data['cashiers'])==1 and report.data['cashiers'][0]['name']==emp.user.username
                assert D(report.data['cashiers'][0]['net_cash'])==D('0.00')
                assert D(report.data['outlets'][0]['refunds'])==D('212.40')
                assert report.data['products'][0]['sku']=='RETAIL-TEST' and D(report.data['products'][0]['base_quantity'])==2
                assert D(report.data['products'][0]['gross'])==D('212.40')
                assert report.data['categories'][0]['name']=='Retail engine products'
                assert cashier.get('/api/v1/retail-performance/').status_code==403
        # Full tracked cash sale after the previous till is closed.
        from apps.inventory.models import InventoryBatch
        with override_settings(AXIS_RETAIL_FEFO_PILOT=True):
            milk=Item.objects.create(category=item.category,name='Tracked retail milk',sku='RET-FEFO-MILK',unit='piece',base_unit=unit,business_type='resale_revenue',reorder_level=0,batch_tracking=True,expiry_tracking=True)
            balance=InventoryBalance.objects.create(item=milk,store=c['outlet_a'],quantity_in_stock=5,weighted_average_cost=100)
            old=InventoryBatch.objects.create(item=milk,store=c['outlet_a'],batch_number='expired',expiry_date=day-timedelta(days=1),quantity=2,remaining_quantity=2,unit_cost=100)
            new=InventoryBatch.objects.create(item=milk,store=c['outlet_a'],batch_number='fresh',expiry_date=day+timedelta(days=2),quantity=3,remaining_quantity=3,unit_cost=100)
            configured=cc.post('/api/v1/retail-catalogue/',dict(store=str(c['outlet_a'].pk),item=str(milk.pk),unit=str(unit.pk),barcodes=['00981'],price=dict(effective_date=str(day),retail_price='118.00',tax_category='standard',tax_rate='18',evidence='Synthetic fresh milk price')),format='json')
            assert configured.status_code==201,configured.data
            till2=cashier.post(root+'tills/',{'store':str(c['outlet_a'].pk),'opening_float':'50'},format='json')
            assert till2.status_code==201,till2.data
            basket2={'store':str(c['outlet_a'].pk),'lines':[{'offer':configured.data['id'],'quantity':'2'}]}
            quote2=cashier.post(root+'quote/',basket2,format='json')
            assert quote2.status_code==200,quote2.data
            assert quote2.data['lots'][0]['batch_number']=='fresh'
            sale2=dict(basket2,till=till2.data['id'],request_key=str(uuid.uuid4()),fingerprint=quote2.data['fingerprint'],tendered='300',confirmed=True)
            assert cashier.post(root+'cash/',sale2,format='json').status_code==400
            sale2['lots_confirmed']=True
            paid=cashier.post(root+'cash/',sale2,format='json')
            assert paid.status_code==201,paid.data
            assert cashier.post(root+'cash/',sale2,format='json').status_code==200
            old.refresh_from_db();new.refresh_from_db();balance.refresh_from_db()
            assert old.remaining_quantity==2 and new.remaining_quantity==1 and balance.quantity_in_stock==3
            tracked_receipt=RetailCashSale.objects.get(pk=paid.data['id'])
            assert tracked_receipt.movements[0]['lots'][0]['batch_id']==str(new.pk)
            approve_journal(actor=review.user,branch_id=c['a'].pk,journal_id=tracked_receipt.journal_id)
            post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=tracked_receipt.journal_id)


@pytest.mark.django_db
def test_fefo_allocation_expiry_and_reservations(operational_context):
    from apps.inventory.models import InventoryBatch
    from apps.inventory.retail_fefo import allocate,consume,lot_evidence
    from django.core.exceptions import ValidationError
    from django.db import transaction
    c=operational_context
    store=c['outlet_a'];day=timezone.localdate()
    item=Item.objects.create(category=Category.objects.create(name='FEFO Products'),name='Milk',sku='FEFO-MILK',unit='piece',business_type='resale_revenue',reorder_level=0,batch_tracking=True,expiry_tracking=True)
    b=InventoryBalance.objects.create(item=item,store=store,quantity_in_stock=11,weighted_average_cost=100)
    def batch(name,expiry,q):
        return InventoryBatch.objects.create(item=item,store=store,batch_number=name,expiry_date=expiry,quantity=q,remaining_quantity=q,unit_cost=100)
    expired=batch('expired',day-timedelta(days=1),2)
    today=batch('today',day,1)
    later=batch('later',day+timedelta(days=8),5)
    first=batch('first',day+timedelta(days=2),3)
    with override_settings(AXIS_RETAIL_FEFO_PILOT=False),pytest.raises(ValidationError):
        allocate(store.pk,{item.pk:D('1')},{item.pk:b},day=day)
    with override_settings(AXIS_RETAIL_FEFO_PILOT=True):
        with pytest.raises(ValidationError):
            allocate(store.pk,{item.pk:D('9')},{item.pk:b},day=day)
        b.quantity_reserved=D('1')
        with pytest.raises(ValidationError):
            allocate(store.pk,{item.pk:D('1')},{item.pk:b},day=day)
        b.quantity_reserved=D('0')
        with transaction.atomic():
            plan=allocate(store.pk,{item.pk:D('4')},{item.pk:b},lock=True,day=day)
            tracked,pieces=plan[item.pk]
            assert tracked
            assert [p['batch_number'] for p in lot_evidence(item.pk,pieces)]==['first','later']
            assert [q for _,q in pieces]==[D('3'),D('1')]
            consume(pieces)
        first.refresh_from_db();later.refresh_from_db();expired.refresh_from_db();today.refresh_from_db()
        assert first.remaining_quantity==0 and later.remaining_quantity==4 and expired.remaining_quantity==2 and today.remaining_quantity==1
