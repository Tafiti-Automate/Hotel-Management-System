from datetime import timedelta
from decimal import Decimal
import pytest
from django.utils import timezone
from apps.hospitality.models import Room,Reservation,GuestFolio,HousekeepingTask,POSCheck,POSOrderLine,POSAccountCharge,CashierSession
from apps.finance.ledger_models import LedgerJournal
from apps.materials_control.models import Recipe,FiscalPeriod
from .test_hospitality_api import operational_context

def send(client,module,**body):
    return client.post('/api/v1/hospitality-departments/'+module+'/',dict(note='Verified operational evidence',**body),format='json')
def get(client,module):
    return client.get('/api/v1/hospitality-departments/'+module+'/')
def record(response):
    assert response.status_code==201,response.data
    return response.data['id']
def ok(response):
    assert response.status_code==200,response.data
    return response.data

@pytest.mark.django_db
def test_maintenance_critical_hold_and_independent_repair(operational_context):
    c=operational_context
    front,fom=c['staff']('Front Office Manager','support-front',c['a'])
    gm,_=c['staff']('General Manager','support-gm',c['a'])
    remote,_=c['staff']('Front Office Manager','support-remote',c['b'])
    today=timezone.localdate();room=c['room_a']
    room.housekeeping_status='inspected';room.save(update_fields=['housekeeping_status'])
    payload=dict(action='create',room=str(room.pk),location='Room 201',category='electrical',description='Critical electrical defect',priority='critical',due_date=today.isoformat(),preventive=False)
    assert send(remote,'maintenance',**payload).status_code==400
    key=record(send(front,'maintenance',**payload))
    assert get(c['bartender'],'maintenance').status_code==403
    assert get(remote,'maintenance').data['records']==[]
    booking=c['front'].post('/api/v1/hospitality-reservations/',dict(branch=str(c['a'].pk),room=str(room.pk),customer=str(c['guest'].pk),reference='MAINT-STAY',arrival_date=today.isoformat(),departure_date=(today+timedelta(days=2)).isoformat()),format='json')
    assert booking.status_code==201,booking.data
    endpoint='/api/v1/hospitality-reservations/'+booking.data['id']+'/'
    assert c['front'].post(endpoint+'check-in/',{},format='json').status_code==400
    assert send(front,'maintenance',action='block_room',id=key).status_code==400
    assert send(front,'maintenance',action='cancel',id=key).status_code==400
    assert not front.get('/api/v1/hospitality-housekeeping/').data['rooms'][0]['ready']
    assert c['front'].post(endpoint+'cancel/',{},format='json').status_code==200
    ok(send(front,'maintenance',action='block_room',id=key))
    room.refresh_from_db();assert room.status=='out_of_order'
    ok(send(front,'maintenance',action='assign',id=key,technician='Approved technician'))
    ok(send(front,'maintenance',action='start',id=key))
    assert send(front,'maintenance',action='complete',id=key,repair_cost='10000').status_code==400
    ok(send(front,'maintenance',action='complete',id=key,repair_cost='10000',cost_reference='EX-001'))
    assert send(front,'maintenance',action='verify',id=key).status_code==403
    assert front.post(f'/api/v1/hospitality-rooms/{room.pk}/change-condition/',dict(condition='return_to_service',reason='Attempt premature release'),format='json').status_code==400
    ok(send(gm,'maintenance',action='verify',id=key))
    ok(send(front,'maintenance',action='release_room',id=key))
    room.refresh_from_db();assert room.status=='vacant' and room.housekeeping_status=='dirty'
    assert HousekeepingTask.objects.filter(room=room,status='unassigned').count()==1

@pytest.mark.django_db
def test_laundry_piece_conservation_and_custody(operational_context):
    c=operational_context
    hk,_=c['staff']('Housekeeping Supervisor','support-laundry',c['a'])
    remote,_=c['staff']('Housekeeping Supervisor','support-laundry-remote',c['b'])
    key=record(send(hk,'laundry',action='create',linen_type='Bath towel',source='Floor 2',quantity=20))
    assert send(remote,'laundry',action='wash',id=key).status_code==400
    assert send(hk,'laundry',action='count',id=key,clean_quantity=18,damaged_quantity=1,missing_quantity=1).status_code==400
    ok(send(hk,'laundry',action='wash',id=key))
    assert send(hk,'laundry',action='count',id=key,clean_quantity=20,damaged_quantity=1,missing_quantity=0).status_code==400
    ok(send(hk,'laundry',action='count',id=key,clean_quantity=18,damaged_quantity=1,missing_quantity=1))
    assert send(hk,'laundry',action='release',id=key,released_quantity=19,destination='Linen room').status_code==400
    assert ok(send(hk,'laundry',action='release',id=key,released_quantity=8,destination='Floor 1'))['status']=='partially_released'
    assert send(hk,'laundry',action='close',id=key).status_code==400
    assert ok(send(hk,'laundry',action='release',id=key,released_quantity=10,destination='Floor 2'))['status']=='released'
    row=ok(send(hk,'laundry',action='close',id=key))
    assert row['released_quantity']==18 and row['status']=='closed'
    assert sum(e['quantity'] for e in row['history'] if e['action']=='custody_release')==18
    assert get(remote,'laundry').data['records']==[]

@pytest.mark.django_db
def test_minibar_matches_original_posted_folio_line_without_second_charge(operational_context):
    c=operational_context;branch=c['a'];today=timezone.localdate()
    hk,_=c['staff']('Housekeeping Supervisor','support-minibar',branch)
    gm,gmp=c['staff']('General Manager','support-minibar-gm',branch)
    remote,_=c['staff']('Housekeeping Supervisor','support-minibar-remote',c['b'])
    room=c['room_a'];room.status='occupied';room.save(update_fields=['status'])
    r=Reservation.objects.create(branch=branch,customer=c['guest'],room=room,reference='MINIBAR-STAY',arrival_date=today,departure_date=today+timedelta(days=2),status='checked_in',checked_in_at=timezone.now(),checked_in_by=c['front_person'])
    folio=GuestFolio.objects.create(branch=branch,reservation=r,opened_by=c['front_person'])
    recipe=Recipe.objects.create(name='Bottled water',outlet=c['outlet_a'],yield_quantity=1,target_food_cost_percent=30,selling_price=1000,status='published')
    payload=dict(action='create',folio=str(folio.pk),recipe=str(recipe.pk),quantity='2',reason='Two bottles consumed')
    assert send(remote,'minibar',**payload).status_code==400
    key=record(send(hk,'minibar',**payload))
    assert send(hk,'minibar',**payload).status_code==400
    from apps.hospitality.folio_settlement import checkout_blockers
    assert any('minibar' in s for s in checkout_blockers(folio))
    assert send(hk,'minibar',action='waive',id=key).status_code==403
    check=POSCheck.objects.create(branch=branch,outlet=c['outlet_a'],reference='MINIBAR-CHECK',reservation=r,opened_by=c['bar_person'],status='settled')
    line=POSOrderLine.objects.create(pos_check=check,recipe=recipe,client_reference='minibar-line',item_name_snapshot=recipe.name,quantity=2,unit_price_snapshot=1000,line_total=2000,entered_by=c['bar_person'])
    assert send(hk,'minibar',action='link_charge',id=key,line=str(line.pk)).status_code==400
    session=CashierSession.objects.create(branch=branch,outlet=c['outlet_a'],cashier=c['bar_person'],opened_at=timezone.now())
    period=FiscalPeriod.objects.create(branch=branch,name='Minibar period',start_date=today-timedelta(days=2),end_date=today+timedelta(days=5))
    journal=LedgerJournal.objects.create(branch=branch,period=period,source_key='minibar-fixture',business_date=today,evidence='Posted fixture',status='posted',prepared_by=gmp.user)
    POSAccountCharge.objects.create(pos_check=check,session=session,journal=journal,method='room_charge',customer=c['guest'],folio=folio,reference='MINIBAR-CHARGE',fingerprint='a'*64,business_date=today,gross=2000,net=2000,tax=0,cogs=500)
    before=LedgerJournal.objects.count()
    assert len(get(hk,'minibar').data['options']['lines'])==1
    row=ok(send(hk,'minibar',action='link_charge',id=key,line=str(line.pk)))
    assert row['status']=='charged' and row['charge_reference']=='MINIBAR-CHARGE'
    assert LedgerJournal.objects.count()==before
    assert not any('minibar' in s for s in checkout_blockers(folio))
    key2=record(send(hk,'minibar',**payload))
    assert send(hk,'minibar',action='link_charge',id=key2,line=str(line.pk)).status_code==400
    assert ok(send(gm,'minibar',action='waive',id=key2))['status']=='waived'
    assert get(remote,'minibar').data['records']==[]

@pytest.mark.django_db
@pytest.mark.parametrize('module,kind',[('events','conference'),('recreation','pool')])
def test_facility_capacity_overlap_and_cancellation(operational_context,module,kind):
    c=operational_context
    operator,_=c['staff']('F&B Manager','support-facility',c['a'])
    remote,_=c['staff']('F&B Manager','support-facility-remote',c['b'])
    facility=record(send(operator,module,action='facility',name='Main facility',kind=kind,capacity=20))
    now=timezone.now();start=now+timedelta(hours=1);end=now+timedelta(hours=2)
    payload=dict(action='create',facility=facility,title='Reserved group',contact_reference='CLIENT-001',start_at=start.isoformat(),end_at=end.isoformat(),attendees=15,quote='100000',service_note='Setup confirmed')
    assert send(remote,module,**payload).status_code==400
    assert send(operator,module,**dict(payload,attendees=21)).status_code==400
    key=record(send(operator,module,**payload))
    assert send(operator,module,**payload).status_code==400
    assert send(operator,module,action='arrive',id=key,actual_attendees=15).status_code==400
    other='recreation' if module=='events' else 'events'
    assert send(operator,other,**payload).status_code==400
    assert ok(send(operator,module,action='cancel',id=key))['status']=='cancelled'
    assert record(send(operator,module,**payload))
    assert get(remote,module).data['records']==[]

@pytest.mark.django_db
def test_lost_property_independent_claim_and_return(operational_context):
    c=operational_context
    manager,_=c['staff']('Front Office Manager','support-lost-manager',c['a'])
    gm,_=c['staff']('General Manager','support-lost-gm',c['a'])
    key=record(send(c['front'],'lost-property',action='create',description='Black umbrella',location='Lobby',custody_location='Secure cabinet',found_at=(timezone.now()-timedelta(minutes=5)).isoformat()))
    assert get(c['bartender'],'lost-property').status_code==403
    assert get(c['other'],'lost-property').data['records']==[]
    assert send(c['front'],'lost-property',action='return',id=key).status_code==400
    ok(send(c['front'],'lost-property',action='transfer',id=key,custody_location='Front Office safe'))
    assert send(c['front'],'lost-property',action='verify_claim',id=key,claim_reference='CLAIM-001').status_code==403
    ok(send(manager,'lost-property',action='verify_claim',id=key,claim_reference='CLAIM-001'))
    assert send(manager,'lost-property',action='return',id=key).status_code==403
    ok(send(gm,'lost-property',action='revoke_claim',id=key))
    ok(send(manager,'lost-property',action='verify_claim',id=key,claim_reference='CLAIM-002'))
    assert ok(send(c['front'],'lost-property',action='return',id=key))['status']=='returned'
    assert send(c['front'],'lost-property',action='return',id=key).status_code==400

@pytest.mark.django_db
def test_preventive_recurrence_schedules_once_on_independent_verification(operational_context):
    from apps.hospitality.models import MaintenanceWorkOrder
    c=operational_context
    front,_=c['staff']('Front Office Manager','recurring-front',c['a'])
    gm,_=c['staff']('General Manager','recurring-gm',c['a'])
    remote,_=c['staff']('General Manager','recurring-remote',c['b'])
    today=timezone.localdate()
    due=today+timedelta(days=2)
    payload=dict(action='create',room=str(c['room_a'].pk),location='Room HVAC',category='hvac',
                 description='Periodic filter inspection',priority='normal',due_date=due.isoformat(),
                 preventive=True,recurrence_days=30)
    assert send(front,'maintenance',**dict(payload,preventive=False)).status_code==400
    assert send(front,'maintenance',**dict(payload,priority='critical')).status_code==400
    assert send(front,'maintenance',**dict(payload,recurrence_days=366)).status_code==400
    key=record(send(front,'maintenance',**payload))
    ok(send(front,'maintenance',action='assign',id=key,technician='Approved technician'))
    ok(send(front,'maintenance',action='start',id=key))
    ok(send(front,'maintenance',action='complete',id=key,repair_cost='0'))
    assert not MaintenanceWorkOrder.objects.filter(previous_order_id=key).exists()
    assert send(remote,'maintenance',action='verify',id=key).status_code==400
    assert send(front,'maintenance',action='verify',id=key).status_code==403
    row=ok(send(gm,'maintenance',action='verify',id=key))
    successor=MaintenanceWorkOrder.objects.get(previous_order_id=key)
    assert successor.due_date==due+timedelta(days=30)
    assert successor.branch_id==c['a'].pk and successor.room_id==c['room_a'].pk
    assert successor.status=='reported' and successor.recurrence_days==30
    assert successor.repair_cost==0 and not successor.technician
    assert any(e['action']=='next_service_scheduled' and e['next_order']==str(successor.pk) for e in row['history'])
    assert send(gm,'maintenance',action='verify',id=key).status_code==400
    assert MaintenanceWorkOrder.objects.filter(previous_order_id=key).count()==1
    ok(send(front,'maintenance',action='cancel',id=str(successor.pk)))
    assert not MaintenanceWorkOrder.objects.filter(previous_order=successor).exists()


@pytest.mark.django_db
def test_laundry_supply_links_signed_department_consumption_once(operational_context):
    from apps.inventory.models import (Category,Item,StoreRequisition,StoreRequisitionItem,
        StockIssue,StockIssueItem,DepartmentConsumption,StockLedger)
    from apps.departments.models import Department
    from apps.hospitality.models import HotelSupplyEvidence
    c=operational_context
    hk,employee=c['staff']('Housekeeping Supervisor','supply-laundry',c['a'])
    gm,_=c['staff']('General Manager','supply-gm',c['a'])
    remote,_=c['staff']('Housekeeping Supervisor','supply-remote',c['b'])
    other,other_employee=c['staff']('Housekeeping Supervisor','supply-other-dept',c['a'])
    other_employee.department=Department.objects.create(name='Other supply cost centre')
    other_employee.save(update_fields=['department'])
    item=Item.objects.create(category=Category.objects.create(name='Laundry test supplies'),name='Detergent',unit='kg',reorder_level=0)
    req=StoreRequisition.objects.create(department=employee.department,requested_by=employee,store=c['outlet_a'])
    req_line=StoreRequisitionItem.objects.create(requisition=req,item=item,quantity_requested=2)
    issue=StockIssue.objects.create(requisition=req,store=c['outlet_a'],issued_by=employee)
    line=StockIssueItem.objects.create(issue=issue,requisition_item=req_line,item=item,quantity=2,dispatched_unit_cost=1250)
    consumption=DepartmentConsumption.objects.create(department=employee.department,stock_issue_item=line,item=item,quantity=2,unit_cost=1250,consumed_on=timezone.localdate())
    payload=dict(action='record_supply',source=str(consumption.pk))
    assert send(hk,'laundry',**payload).status_code==400
    issue.fulfillment_status=StockIssue.STATUS_COMPLETED
    issue.inventory_changes_applied=True
    issue.signed_at=timezone.now()
    issue.received_by=employee
    issue.save()
    assert send(remote,'laundry',**payload).status_code==400
    assert send(other,'laundry',**payload).status_code==400
    before=StockLedger.objects.count()
    assert len(get(hk,'laundry').data['options']['supply_sources'])==1
    record(send(hk,'laundry',**payload))
    assert send(hk,'laundry',**payload).status_code==400
    assert get(hk,'laundry').data['options']['supply_sources']==[]
    assert 'issued_cost_ugx' not in get(hk,'laundry').data['supplies'][0]
    assert get(gm,'laundry').data['supplies'][0]['issued_cost_ugx']=='2500.00'
    assert get(other,'laundry').data['supplies']==[]
    assert StockLedger.objects.count()==before
    assert HotelSupplyEvidence.objects.count()==DepartmentConsumption.objects.count()==1


@pytest.mark.django_db
def test_minibar_supply_requires_completed_assigned_outlet_and_matching_recipe(operational_context):
    from apps.inventory.models import Category,Item,InventoryBalance,StockTransfer,StockTransferItem,StockLedger
    from apps.materials_control.models import OutletAssignment,RecipeIngredient
    from apps.hospitality.models import HotelSupplyEvidence
    c=operational_context
    hk,employee=c['staff']('Housekeeping Supervisor','supply-minibar',c['a'])
    gm,_=c['staff']('General Manager','minibar-supply-gm',c['a'])
    from apps.inventory.models import StoreLocation
    source=StoreLocation.objects.create(branch=c['a'],name='Minibar main store')
    item=Item.objects.create(category=Category.objects.create(name='Minibar test stock'),name='Bottled water',unit='each',reorder_level=0)
    recipe=Recipe.objects.create(name='Minibar water',outlet=c['outlet_a'],yield_quantity=1,target_food_cost_percent=30,selling_price=1000)
    RecipeIngredient.objects.create(recipe=recipe,item=item,quantity=1)
    recipe.publish(employee.user)
    wrong=Recipe.objects.create(name='Wrong outlet',outlet=c['outlet_b'],yield_quantity=1,target_food_cost_percent=30,selling_price=1000,status='published')
    InventoryBalance.objects.create(store=source,item=item,quantity_in_stock=10,weighted_average_cost=500)
    transfer=StockTransfer.objects.create(from_store=source,to_store=c['outlet_a'],requested_by=employee)
    line=StockTransferItem.objects.create(stock_transfer=transfer,item=item,quantity=5)
    payload=dict(action='record_supply',source=str(line.pk),recipe=str(recipe.pk))
    OutletAssignment.objects.create(employee=employee,outlet=c['outlet_a'],is_active=True)
    assert send(hk,'minibar',**payload).status_code==400
    transfer.approve(approved_by=employee)
    transfer.dispatch(dispatched_by=employee)
    assert send(hk,'minibar',**payload).status_code==400
    transfer.receive(received_by=employee)
    assert send(hk,'minibar',**dict(payload,recipe=str(wrong.pk))).status_code==400
    before=StockLedger.objects.count()
    record(send(hk,'minibar',**payload))
    assert send(hk,'minibar',**payload).status_code==400
    assert StockLedger.objects.count()==before
    assert InventoryBalance.objects.get(store=c['outlet_a'],item=item).quantity_in_stock==5
    assert get(gm,'minibar').data['supplies'][0]['recipe']=='Minibar water'
    assert HotelSupplyEvidence.objects.count()==1


@pytest.mark.django_db
def test_event_credit_link_is_independent_scoped_and_blocks_unsafe_cancellation(operational_context):
    from apps.finance.ledger_models import LedgerAccount
    from apps.hospitality.models import POSSettlementAuthorization
    c=operational_context
    front,operator=c['staff']('Front Office Manager','event-billing-front',c['a'])
    gm,reviewer=c['staff']('General Manager','event-billing-gm',c['a'])
    _,finance=c['staff']('Financial Manager','event-billing-fin',c['a'])
    remote,_=c['staff']('General Manager','event-billing-remote',c['b'])
    facility=record(send(front,'events',action='facility',name='Event venue',kind='banquet',capacity=50))
    start=timezone.now()+timedelta(days=2)
    end=start+timedelta(hours=1)
    day=timezone.localtime(start).date()
    last=timezone.localtime(end-timedelta(microseconds=1)).date()
    payload=dict(action='create',facility=facility,title='Client event',customer=str(c['guest'].pk),
                 contact_reference='EV-001',start_at=start.isoformat(),end_at=end.isoformat(),attendees=20,quote='50000')
    key=record(send(front,'events',**payload))
    account=LedgerAccount.objects.create(branch=c['a'],code='EVENT-AR',name='Event receivable',kind='asset',report_group='Receivables')
    auth=POSSettlementAuthorization.objects.create(branch=c['a'],outlet=c['outlet_a'],method='event_charge',
        label='EV-001 catering credit',customer=c['guest'],account=account,limit=50000,starts_on=day,ends_on=last,
        evidence='Approved event credit',status='approved',prepared_by=finance.user,approved_by=reviewer.user)
    body=dict(action='link_event_credit',id=key,authorization=str(auth.pk))
    assert send(front,'events',**body).status_code==403
    assert send(remote,'events',**body).status_code==400
    assert len(get(gm,'events').data['options']['event_credits'])==1
    before=LedgerJournal.objects.count()
    row=ok(send(gm,'events',**body))
    assert row['billing_status']=='event_credit_approved'
    assert row['posted_event_charges']=='0.00'
    assert send(gm,'events',**body).status_code==400
    assert get(gm,'events').data['options']['event_credits']==[]
    assert send(front,'events',action='cancel',id=key).status_code==400
    auth.status='closed';auth.save(update_fields=['status'])
    assert ok(send(front,'events',action='cancel',id=key))['status']=='cancelled'
    assert LedgerJournal.objects.count()==before


@pytest.mark.django_db
def test_recreation_membership_requires_posted_full_payment(operational_context):
    from apps.hospitality.models import POSMembership,MembershipPlan,MembershipInvoice,MembershipReceipt
    from apps.finance.ledger_models import LedgerAccount
    c=operational_context
    front,operator=c['staff']('Front Office Manager','recreation-billing-front',c['a'])
    member=POSMembership.objects.create(branch=c['a'],customer=c['guest'],membership_number='WELL-001')
    plan=MembershipPlan.objects.create(branch=c['a'],name='Wellness plan',fee=100000,duration_days=30)
    today=timezone.localdate()
    period=FiscalPeriod.objects.create(branch=c['a'],name='Wellness period',start_date=today-timedelta(days=1),end_date=today+timedelta(days=31))
    ar=LedgerAccount.objects.create(branch=c['a'],code='MEM-AR',name='Membership receivable',kind='asset',report_group='Receivables')
    deferred=LedgerAccount.objects.create(branch=c['a'],code='MEM-DEF',name='Membership liability',kind='liability',report_group='Liabilities')
    journal=LedgerJournal.objects.create(branch=c['a'],period=period,source_key='wellness-invoice-fixture',
        business_date=today,evidence='Posted invoice fixture',status='posted',prepared_by=operator.user)
    invoice=MembershipInvoice.objects.create(member=member,plan=plan,plan_name=plan.name,amount=100000,
        start=today,end=today+timedelta(days=29),due=today,receivable=ar,deferred=deferred,journal=journal)
    facility=record(send(front,'recreation',action='facility',name='Wellness pool',kind='pool',capacity=20))
    start=timezone.now()+timedelta(hours=1);end=start+timedelta(hours=1)
    key=record(send(front,'recreation',action='create',facility=facility,title='Member swim',customer=str(c['guest'].pk),
        contact_reference='WELL-001',start_at=start.isoformat(),end_at=end.isoformat(),attendees=1,quote='0'))
    body=dict(action='link_membership',id=key,invoice=str(invoice.pk))
    assert send(front,'recreation',**body).status_code==400
    receipt_journal=LedgerJournal.objects.create(branch=c['a'],period=period,source_key='wellness-receipt-fixture',
        business_date=today,evidence='Receipt fixture',status='draft',prepared_by=operator.user)
    MembershipReceipt.objects.create(invoice=invoice,branch=c['a'],reference='WELL-PAY',amount=100000,method='bank',journal=receipt_journal)
    assert send(front,'recreation',**body).status_code==400
    receipt_journal.status='posted';receipt_journal.save(update_fields=['status'])
    before=LedgerJournal.objects.count()
    assert ok(send(front,'recreation',**body))['billing_status']=='membership_paid'
    assert send(front,'recreation',**body).status_code==400
    member.is_active=False;member.save(update_fields=['is_active'])
    assert get(front,'recreation').data['records'][0]['billing_status']=='membership_review_required'
    assert LedgerJournal.objects.count()==before


@pytest.mark.django_db
def test_lost_property_disposal_needs_expired_retention_and_independent_approval(operational_context):
    c=operational_context
    front,operator=c['staff']('Front Office Manager','disposal-front',c['a'])
    gm,reviewer=c['staff']('General Manager','disposal-gm',c['a'])
    remote,_=c['staff']('General Manager','disposal-remote',c['b'])
    today=timezone.localdate()
    key=record(send(c['front'],'lost-property',action='create',description='Unclaimed umbrella',
        location='Lobby',custody_location='Secure cabinet',found_at=(timezone.now()-timedelta(days=100)).isoformat()))
    body=dict(action='request_disposal',id=key,disposal_method='donation')
    assert send(front,'lost-property',**body).status_code==400
    assert send(front,'lost-property',action='set_retention',id=key,retain_until=today.isoformat(),retention_policy='Hotel policy LP-001').status_code==403
    assert send(remote,'lost-property',action='set_retention',id=key,retain_until=today.isoformat(),retention_policy='Hotel policy LP-001').status_code==400
    ok(send(gm,'lost-property',action='set_retention',id=key,retain_until=(today-timedelta(days=1)).isoformat(),retention_policy='Hotel policy LP-001'))
    assert send(gm,'lost-property',action='set_retention',id=key,retain_until=(today-timedelta(days=2)).isoformat(),retention_policy='Hotel policy LP-001').status_code==400
    assert send(c['front'],'lost-property',**body).status_code==403
    assert ok(send(front,'lost-property',**body))['status']=='disposal_requested'
    assert send(front,'lost-property',action='approve_disposal',id=key).status_code==403
    assert send(c['front'],'lost-property',action='dispose',id=key,disposal_reference='Donation receipt 001').status_code==400
    assert ok(send(gm,'lost-property',action='approve_disposal',id=key))['status']=='disposal_approved'
    assert send(front,'lost-property',action='verify_claim',id=key,claim_reference='CLAIM-001').status_code==400
    ok(send(front,'lost-property',action='revoke_disposal',id=key))
    ok(send(front,'lost-property',**body))
    ok(send(gm,'lost-property',action='approve_disposal',id=key))
    row=ok(send(c['front'],'lost-property',action='dispose',id=key,disposal_reference='Donation receipt 001'))
    assert row['status']=='disposed' and row['disposal_reference']=='Donation receipt 001'
    assert send(c['front'],'lost-property',action='dispose',id=key,disposal_reference='Donation receipt 002').status_code==400


@pytest.mark.django_db
@pytest.mark.parametrize('role,module',[
    ('Engineering Supervisor','maintenance'),('Laundry Supervisor','laundry'),
    ('Minibar Supervisor','minibar'),('Banquet & Events Supervisor','events'),
    ('Recreation Supervisor','recreation')])
def test_supporting_roles_have_only_their_department_workspace(operational_context,role,module):
    c=operational_context
    client,employee=c['staff'](role,'dedicated-'+module,c['a'])
    assert not employee.user.get_all_permissions()
    for other in ('maintenance','laundry','minibar','events','recreation','lost-property'):
        response=get(client,other)
        assert response.status_code==(200 if other==module else 403)
        if other==module:
            assert response.data['can_write'] and not response.data['manager']
    assert send(client,module,action='approve_disposal',id=str(c['room_a'].pk)).status_code==400
