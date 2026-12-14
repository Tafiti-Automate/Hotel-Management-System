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

@pytest.mark.django_db
@pytest.mark.parametrize('channel',['mobile_money','card','bank_transfer'])
@pytest.mark.parametrize('mixed',[False,True])
def test_matched_electronic_receipt_posts_stock_once_without_till_cash(operational_context,channel,mixed):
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
    before=CashFlow.objects.count()
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg,POS_ELECTRONIC_EVIDENCE_OUTLETS=str(outlet.pk)):
        fp=cashier.get(url+'bill-preview/').data['bill_fingerprint']
        evidence=cashier.post(url+'electronic-evidence/',dict(channel=channel,reference='PAY-TEST-001',amount='7800' if mixed else '11800',mixed=mixed,bill_fingerprint=fp),format='json')
        assert evidence.status_code==201,evidence.data
        body=dict(evidence=evidence.data['id'],bill_fingerprint=fp,cash_amount='4000' if mixed else '0',cash_confirmed=mixed)
        assert cashier.post(url+'settle-electronic/',body,format='json').status_code==400
        review=f"/api/v1/financial-reports/electronic-evidence/{evidence.data['id']}/review/"
        matched=fm.post(review,dict(decision='matched',note='Verified external statement line'),format='json')
        assert matched.status_code==200,matched.data
        assert cashier.post(url+'settle-electronic/',body,format='json').status_code==400 # no approved clearing account
        OperationalAccountMapping.objects.create(branch=branch,outlet=outlet,profile='pos_'+channel,accounts={'clearing':'clear'},status='approved',prepared_by=finance.user,reviewed_by=manager.user,evidence='Verified clearing policy')
        assert cashier.post(url+'settle-cash/',dict(amount='11800',bill_fingerprint=fp),format='json').status_code==400
        assert cashier.post(url+'settle-electronic/',dict(body,bill_fingerprint='stale'),format='json').status_code==400
        assert c['bartender'].post(url+'settle-electronic/',body,format='json').status_code==403
        if mixed:
            assert cashier.post(url+'settle-electronic/',dict(body,cash_amount='3999'),format='json').status_code==400
            assert cashier.post(url+'settle-electronic/',dict(body,cash_confirmed=False),format='json').status_code==400
            bal.refresh_from_db();assert bal.quantity_in_stock==10
        first=cashier.post(url+'settle-electronic/',body,format='json');assert first.status_code==201,first.data
        retry=cashier.post(url+'settle-electronic/',body,format='json');assert retry.status_code==200,retry.data
        assert first.data['receipt_number']==retry.data['receipt_number']
        assert cashier.get(url+'electronic-receipt/').status_code==200
        assert cashier.get(url+'electronic-evidence-status/').data[0]['status']=='settled'
    receipt=POSElectronicReceipt.objects.get(pos_check=check)
    bal.refresh_from_db();batch.refresh_from_db();check.refresh_from_db()
    assert check.status=='settled' and bal.quantity_in_stock==9 and batch.remaining_quantity==9
    assert not POSCashReceipt.objects.exists() and CashFlow.objects.count()==before+int(mixed)
    assert till_summary(session)['expected_cash']==('9000.00' if mixed else '5000.00')
    assert StockLedger.objects.filter(reference_id=receipt.pk,quantity_out=1).count()==1
    assert receipt.tax==D('1800') and receipt.net==D('10000') and receipt.cogs==D('2000')
    assert receipt.journal.lines.get(account__code='clear').debit==D('7800' if mixed else '11800')
    if mixed:assert receipt.journal.lines.get(account__code='cash').debit==D('4000')
    approve_journal(actor=manager.user,branch_id=branch.pk,journal_id=receipt.journal_id)
    post_journal(actor=finance.user,branch_id=branch.pk,journal_id=receipt.journal_id)
    from apps.finance.pos_report_centre import native_sales
    rows=native_sales(branch.pk,(today,today),outlet.pk)
    assert len(rows)==1 and rows[0]['method']==('mixed' if mixed else channel) and rows[0]['gross']==D('11800')
    from apps.hospitality.day_close import report
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        daily=report(outlet,today)
        assert daily['electronic_sales']==('7800.00' if mixed else '11800.00') and daily['cash_sales']==('4000.00' if mixed else '0.00')
    from apps.finance.pos_report_centre import build_rows
    breakdown={r['group']:r['gross'] for r in build_rows('tender-breakdown',branch.pk,(today,today),outlet.pk)}
    assert breakdown==({channel:D('7800'),'cash':D('4000')} if mixed else {channel:D('11800')})
