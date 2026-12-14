"""Property-scoped supporting department registers. Explicit transitions, no invented GL or inventory movements."""
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied,ValidationError,NotFound
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.departments.models import Branch
from apps.customers.models import Customer
from django.db.models import Sum, F
from apps.finance.asset_models import FixedAsset
from apps.materials_control.models import Recipe, OutletAssignment
from apps.inventory.models import DepartmentConsumption, StockIssue, StockTransferItem
from .models import (MaintenanceWorkOrder,LaundryBatch,MinibarObservation,HotelFacility,FacilityBooking,LostProperty,Room,GuestFolio,POSOrderLine,POSAccountCharge,HotelSupplyEvidence,PropertyGuest,POSMembership,POSSettlementAuthorization,MembershipInvoice)
from .services import assigned_employee
from .housekeeping import event
GM='General Manager';FO='Front Office Manager';HK='Housekeeping Supervisor';REC='Receptionist';FB='F&B Manager'
WRITERS={'maintenance':(FO,'Engineering Supervisor'), 'laundry':(HK,'Laundry Supervisor'), 'minibar':(HK,FO,'Minibar Supervisor'), 'events':(FB,FO,'Banquet & Events Supervisor'), 'recreation':(FO,FB,'Recreation Supervisor'), 'lost-property':(REC,FO,HK)}
READERS={k:set(v)|{GM,FO} for k,v in WRITERS.items()}
READERS['minibar'].add(REC);READERS['events'].add(REC);READERS['recreation'].add(REC)
READERS['maintenance'].add(HK)
FACILITY_KINDS={'events':('conference','banquet','event_hall'),'recreation':('gym','pool','sauna','spa')}
MODELS={'maintenance':MaintenanceWorkOrder,'laundry':LaundryBatch,'minibar':MinibarObservation,'events':FacilityBooking,'recreation':FacilityBooking,'lost-property':LostProperty}
ACTIVE_MAINTENANCE=('reported','assigned','in_progress','awaiting_verification')
def blocked_by_maintenance(room):
    return MaintenanceWorkOrder.objects.filter(room=room,status__in=ACTIVE_MAINTENANCE,priority='critical').exists()
def minibar_pending(folio):
    return MinibarObservation.objects.filter(folio=folio,status='observed').exists()
def scope(request,module):
    roles=set(request.user.groups.values_list('name',flat=True))
    if module not in READERS:raise NotFound('Department not found.')
    if request.user.is_superuser or 'System Administrator' in roles or not roles.intersection(READERS[module]):raise PermissionDenied('Assigned department access required.')
    return assigned_employee(request.user),roles
def clean_text(value,maxlen=250,minlen=1):
    return serializers.CharField(max_length=maxlen,min_length=minlen).run_validation(value)
def identifier(value):return serializers.UUIDField().run_validation(value)
def integer(value,minimum=0):return serializers.IntegerField(min_value=minimum,max_value=1000000).run_validation(value)
def money(value):return serializers.DecimalField(max_digits=18,decimal_places=2,min_value=Decimal('0')).run_validation(value)
def day(value):return serializers.DateField().run_validation(value)
def time(value):return serializers.DateTimeField().run_validation(value)
def choice(value,choices):
    return serializers.ChoiceField(choices=choices).run_validation(value)
def get(q,value,message):
    row=q.filter(pk=identifier(value)).first()
    if not row:raise ValidationError(message)
    return row
def room_for(branch,value):
    return get(Room.objects.filter(branch_id=branch,is_active=True),value,'Active room in your property required.') if value else None
def history(row,user,action,note,**extra):
    row.history=[*row.history,event(user,action,note,**extra)]
def base(user,branch,note,status):
    return dict(branch_id=branch,created_by=user,status=status,history=[event(user,'created',note)])
def serial(row,module):
    d=dict(id=str(row.pk),status=row.status,created_at=row.created_at.isoformat(),history=row.history)
    def fields(*keys):
        for k in keys:
            v=getattr(row,k)
            d[k]=v.isoformat() if hasattr(v,'isoformat') else str(v) if isinstance(v,Decimal) else v
    if module=='maintenance':
        fields('location','category','description','priority','due_date','preventive','recurrence_days','technician','repair_cost','cost_reference')
        d['room']=row.room.number if row.room_id else '';d['asset']=row.asset.tag+' — '+row.asset.name if row.asset_id else ''
        d['previous_order']=str(row.previous_order_id) if row.previous_order_id else ''
    elif module=='laundry':
        fields('linen_type','source','quantity','clean_quantity','damaged_quantity','missing_quantity','released_quantity','destination')
    elif module=='minibar':
        fields('quantity','reason');d.update(room=row.room.number,recipe=row.recipe.name,folio=str(row.folio_id),charge_reference=row.charge.reference if row.charge_id else '')
    elif module in FACILITY_KINDS:
        fields('title','contact_reference','start_at','end_at','attendees','actual_attendees','quote','service_note','billing_reference')
        d.update(facility=row.facility.name,kind=row.facility.kind,
                 customer=row.customer.name if row.customer_id else '',
                 customer_id=str(row.customer_id or ''),
                 event_authorization=str(row.event_authorization_id or ''),
                 membership_invoice=str(row.membership_invoice_id or ''),
                 billing_status='unlinked')
        if row.event_authorization_id:
            a=row.event_authorization
            posted=a.charges.filter(journal__status='posted',journal__branch_id=row.branch_id,
                                    pos_check__branch_id=row.branch_id,pos_check__outlet_id=a.outlet_id,
                                    customer_id=row.customer_id,method='event_charge')
            d.update(billing_status='event_credit_'+a.status,authorized_limit=str(a.limit),
                     posted_event_charges=str(posted.aggregate(total=Sum('gross'))['total'] or Decimal('0.00')),
                     authorization_label=a.label)
        elif row.membership_invoice_id:
            d.update(billing_status='membership_paid' if membership_covers(row,row.membership_invoice) else 'membership_review_required',
                     membership_plan=row.membership_invoice.plan_name)

    else:
        fields('description','location','custody_location','found_at','claim_reference','retain_until','retention_policy','disposal_method','disposal_reference');d['room']=row.room.number if row.room_id else ''
        d['disposal_eligible']=bool(row.retain_until and row.retention_policy and timezone.localdate()>row.retain_until and row.status=='held')
    return d
def query(module,branch):
    q=MODELS[module].objects.filter(branch_id=branch)
    if module in FACILITY_KINDS:q=q.filter(facility__branch_id=branch,facility__kind__in=FACILITY_KINDS[module])
    return q
def can_write(module,roles):
    return bool(roles.intersection(WRITERS[module]))
def require_write(module,roles):
    if not can_write(module,roles):raise PermissionDenied('Department operator required.')
def require_manager(roles):
    if GM not in roles:raise PermissionDenied('Independent General Manager review required.')
def state(row,*allowed):
    if row.status not in allowed:raise ValidationError('Action is not valid in the current status.')
def facility_options(branch,module):
    return HotelFacility.objects.filter(branch_id=branch,kind__in=FACILITY_KINDS[module])
def slots(q):return q.exclude(status__in=('cancelled',))
def supply_sources(module, emp):
    """Return only signed, already-posted sources within the employee's responsibility."""
    if module == 'laundry':
        if not emp.department_id:
            return DepartmentConsumption.objects.none()
        return DepartmentConsumption.objects.filter(
            department_id=emp.department_id,
            stock_issue_item__issue__store__branch_id=emp.branch_id,
            stock_issue_item__issue__requisition__department_id=emp.department_id,
            stock_issue_item__issue__requisition__requested_by__branch_id=emp.branch_id,
            stock_issue_item__issue__fulfillment_status=StockIssue.STATUS_COMPLETED,
            stock_issue_item__issue__inventory_changes_applied=True,
            stock_issue_item__issue__signed_at__isnull=False,
            stock_issue_item__issue__received_by__isnull=False,
            quantity__gt=0,
        ).exclude(pk__in=HotelSupplyEvidence.objects.filter(consumption__isnull=False).values('consumption_id'))
    outlets=OutletAssignment.objects.filter(employee=emp,is_active=True,outlet__branch_id=emp.branch_id,outlet__is_active=True).values('outlet_id')
    return StockTransferItem.objects.filter(
        stock_transfer__to_store_id__in=outlets,
        stock_transfer__from_store__branch_id=emp.branch_id,
        stock_transfer__status='completed',stock_transfer__inventory_changes_applied=True,
        stock_transfer__received_at__isnull=False,stock_transfer__received_by__isnull=False,
        base_quantity__gt=0,
    ).exclude(pk__in=HotelSupplyEvidence.objects.filter(transfer_line__isnull=False).values('transfer_line_id'))

def supply_payload(module, emp, roles):
    records=HotelSupplyEvidence.objects.filter(branch_id=emp.branch_id)
    if module=='laundry':
        records=records.filter(consumption__isnull=False)
        if GM not in roles:
            records=records.filter(consumption__department_id=emp.department_id)
        records=records.select_related('consumption__item','consumption__stock_issue_item__issue')
        rows=[]
        for r in records.order_by('-created_at','pk')[:500]:
            c=r.consumption
            row=dict(id=str(r.pk),item=c.item.name,quantity=str(c.quantity),unit=c.item.unit,
                     reference=c.stock_issue_item.issue.issue_no,recorded_at=r.created_at.isoformat(),note=r.note)
            if GM in roles:
                row['issued_cost_ugx']=str(c.total_cost.quantize(Decimal('.01')))
            rows.append(row)
        sources=[dict(id=str(c.pk),label=c.stock_issue_item.issue.issue_no+' · '+c.item.name+' × '+str(c.quantity))
                 for c in supply_sources(module,emp).select_related('item','stock_issue_item__issue')[:500]] if can_write(module,roles) else []
    else:
        records=records.filter(transfer_line__isnull=False)
        if GM not in roles:
            outlets=OutletAssignment.objects.filter(employee=emp,is_active=True,outlet__branch_id=emp.branch_id).values('outlet_id')
            records=records.filter(transfer_line__stock_transfer__to_store_id__in=outlets)
        rows=[dict(id=str(r.pk),item=r.transfer_line.item.name,quantity=str(r.transfer_line.base_quantity),
                   unit=r.transfer_line.item.unit,reference=str(r.transfer_line.stock_transfer_id),
                   outlet=r.transfer_line.stock_transfer.to_store.name,recipe=r.recipe.name,
                   recorded_at=r.created_at.isoformat(),note=r.note)
              for r in records.select_related('transfer_line__item','transfer_line__stock_transfer__to_store','recipe').order_by('-created_at','pk')[:500]]
        sources=[dict(id=str(l.pk),label=l.stock_transfer.to_store.name+' · '+l.item.name+' × '+str(l.base_quantity)+' · '+str(l.stock_transfer_id))
                 for l in supply_sources(module,emp).select_related('item','stock_transfer__to_store')[:500]] if can_write(module,roles) else []
    return rows,sources

def record_supply(request,module,emp,roles,v,note):
    require_write(module,roles)
    if module not in ('laundry','minibar'):
        raise ValidationError('Supply evidence is available only for laundry and minibar.')
    source=get(supply_sources(module,emp),v.get('source'),'An unused, completed supply source in your assigned scope is required.')
    if module=='laundry':
        if source.quantity!=source.stock_issue_item.base_quantity or source.item_id!=source.stock_issue_item.item_id:
            raise ValidationError('Consumption does not match the signed issue line.')
        row=HotelSupplyEvidence.objects.create(branch_id=emp.branch_id,created_by=request.user,consumption=source,note=note)
    else:
        recipe=get(Recipe.objects.filter(outlet_id=source.stock_transfer.to_store_id,status='published',
                   is_sub_recipe=False,ingredients__item_id=source.item_id),v.get('recipe'),
                   'Choose a published menu item at the receiving outlet containing this direct Article.')
        row=HotelSupplyEvidence.objects.create(branch_id=emp.branch_id,created_by=request.user,transfer_line=source,recipe=recipe,note=note)
    return Response(dict(id=str(row.pk)),status=201)

def booking_customers(branch):
    return Customer.objects.filter(is_active=True).filter(
        Q(pk__in=PropertyGuest.objects.filter(branch_id=branch).values('customer_id')) |
        Q(pk__in=POSMembership.objects.filter(branch_id=branch,is_active=True).values('customer_id')))

def booking_dates(row):
    return timezone.localtime(row.start_at).date(),timezone.localtime(row.end_at-timedelta(microseconds=1)).date()

def membership_covers(row, invoice):
    start,end=booking_dates(row)
    today=timezone.localdate()
    if not row.customer_id or not (
        invoice.member.branch_id==row.branch_id and invoice.member.customer_id==row.customer_id
        and invoice.member.is_active and invoice.member.customer.is_active
        and invoice.plan.branch_id==row.branch_id and invoice.journal.branch_id==row.branch_id
        and invoice.journal.status=='posted' and invoice.journal.business_date<=today
        and invoice.start<=start and invoice.end>=end
    ):
        return False
    paid=invoice.receipts.filter(branch_id=row.branch_id,journal__branch_id=row.branch_id,
                                 journal__status='posted',journal__business_date__lte=today).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    return paid==invoice.amount

def create(request,module,branch,roles,v,note):
    require_write(module,roles);user=request.user
    if module=='maintenance':
        room=room_for(branch,v.get('room'));asset=get(FixedAsset.objects.filter(branch_id=branch,disposal__isnull=True),v['asset'],'Asset at this property required.') if v.get('asset') else None
        priority=choice(v.get('priority'),('normal','urgent','critical'))
        preventive=serializers.BooleanField().run_validation(v.get('preventive',False))
        recurrence=serializers.IntegerField(min_value=0,max_value=365).run_validation(v.get('recurrence_days',0))
        if recurrence and (not preventive or priority=='critical'):
            raise ValidationError('Recurring schedules require normal or urgent preventive work. Critical defects must be managed separately.')
        return MaintenanceWorkOrder.objects.create(**base(user,branch,note,'reported'),room=room,asset=asset,location=clean_text(v.get('location'),150),category=choice(v.get('category'),('electrical','plumbing','hvac','equipment','building','other')),description=clean_text(v.get('description'),500),priority=priority,due_date=day(v.get('due_date')),preventive=preventive,recurrence_days=recurrence)
    if module=='laundry':
        return LaundryBatch.objects.create(**base(user,branch,note,'received'),linen_type=clean_text(v.get('linen_type'),100),source=clean_text(v.get('source'),150),quantity=integer(v.get('quantity'),1))
    if module=='minibar':
        folio=get(GuestFolio.objects.filter(branch_id=branch,status='open',reservation__status='checked_in',reservation__room__status='occupied',reservation__room__is_active=True,reservation__room__branch_id=branch),v.get('folio'),'Open occupied guest folio required.')
        recipe=get(Recipe.objects.filter(outlet__branch_id=branch,outlet__is_active=True,status='published',is_sub_recipe=False),v.get('recipe'),'Recipe at this property required.')
        qty=serializers.DecimalField(max_digits=14,decimal_places=4,min_value=Decimal('.0001')).run_validation(v.get('quantity'))
        if MinibarObservation.objects.filter(folio=folio,recipe=recipe,status='observed').exists():raise ValidationError('An unresolved observation already exists for this item and folio.')
        return MinibarObservation.objects.create(**base(user,branch,note,'observed'),folio=folio,room=folio.reservation.room,recipe=recipe,quantity=qty,reason=clean_text(v.get('reason'),250))
    if module in FACILITY_KINDS:
        facility=get(facility_options(branch,module),v.get('facility'),'Facility in this department required.')
        start,end=time(v.get('start_at')),time(v.get('end_at'));attendees=integer(v.get('attendees'),1)
        if end<=start or start<timezone.now() or attendees>facility.capacity:raise ValidationError('Future valid interval and capacity required.')
        if slots(facility.bookings).filter(start_at__lt=end,end_at__gt=start).exists():raise ValidationError('Facility already booked for overlapping interval.')
        customer=get(booking_customers(branch),v['customer'],'Registered customer in this property required.') if v.get('customer') else None
        return FacilityBooking.objects.create(**base(user,branch,note,'reserved'),facility=facility,customer=customer,title=clean_text(v.get('title'),150),contact_reference=clean_text(v.get('contact_reference'),100),start_at=start,end_at=end,attendees=attendees,quote=money(v.get('quote',0)),service_note=clean_text(v.get('service_note') or 'No additional arrangements',500))
    found=time(v.get('found_at'))
    if found>timezone.now():raise ValidationError('Found date cannot be in the future.')
    return LostProperty.objects.create(**base(user,branch,note,'held'),room=room_for(branch,v.get('room')),description=clean_text(v.get('description'),300),location=clean_text(v.get('location'),150),custody_location=clean_text(v.get('custody_location'),150),found_at=found)
def update(request,module,branch,roles,row,action,v,note):
    user=request.user
    if module=='maintenance':
        if action=='verify':
            require_manager(roles);state(row,'awaiting_verification')
            if row.completed_by_id==user.pk:raise PermissionDenied('Independent repair verification required.')
            row.status='verified'
            if row.recurrence_days:
                # Completion-based recurrence; an early verification never advances the planned due date.
                next_due=max(row.due_date,timezone.localdate())+timedelta(days=row.recurrence_days)
                successor=MaintenanceWorkOrder.objects.create(
                    **base(user,branch,note,'reported'),previous_order=row,room=row.room,asset=row.asset,
                    location=row.location,category=row.category,description=row.description,priority=row.priority,
                    due_date=next_due,preventive=True,recurrence_days=row.recurrence_days)
                history(row,user,'next_service_scheduled',note,next_order=str(successor.pk),due_date=next_due.isoformat())
        else:
            require_write(module,roles)
            if action=='assign':
                state(row,'reported','assigned');row.technician=clean_text(v.get('technician'),120);row.status='assigned'
            elif action=='start':state(row,'assigned');row.status='in_progress'
            elif action=='complete':
                state(row,'in_progress');row.repair_cost=money(v.get('repair_cost',0));row.cost_reference=clean_text(v.get('cost_reference'),120) if row.repair_cost else ''
                row.completed_by=user;row.status='awaiting_verification'
            elif action=='cancel':
                state(row,'reported','assigned');row.status='cancelled'
                if row.priority=='critical':raise ValidationError('Critical defects require repair and verification, not cancellation.')
            elif action=='block_room':
                state(row,*ACTIVE_MAINTENANCE)
                if not row.room_id:raise ValidationError('Work order has no room.')
                from .services import change_room_condition
                change_room_condition(user,row.room,'out_of_order',note)
            elif action=='release_room':
                state(row,'verified')
                if not row.room_id:raise ValidationError('Work order has no room.')
                from .services import change_room_condition
                change_room_condition(user,row.room,'return_to_service',note)
            else:raise ValidationError('Unsupported maintenance action.')
    elif module=='laundry':
        require_write(module,roles)
        if action=='wash':state(row,'received');row.status='processing'
        elif action=='count':
            state(row,'processing')
            clean=integer(v.get('clean_quantity'));damaged=integer(v.get('damaged_quantity'));missing=integer(v.get('missing_quantity'))
            if clean+damaged+missing!=row.quantity:raise ValidationError('Clean, damaged and missing quantities must exactly reconcile to received pieces.')
            row.clean_quantity=clean;row.damaged_quantity=damaged;row.missing_quantity=missing;row.status='counted'
        elif action=='release':
            state(row,'counted','partially_released');qty=integer(v.get('released_quantity'),1)
            if qty>row.clean_quantity-row.released_quantity:raise ValidationError('Cannot release more than available clean pieces.')
            dest=clean_text(v.get('destination'),150);row.destination=dest;row.released_quantity+=qty
            history(row,user,'custody_release',note,quantity=qty,destination=dest)
            row.status='partially_released' if row.released_quantity<row.clean_quantity else 'released'
        elif action=='close':
            state(row,'counted','released')
            if row.released_quantity!=row.clean_quantity:raise ValidationError('Release all clean pieces first.')
            row.status='closed'
        else:raise ValidationError('Unsupported laundry action.')
    elif module=='minibar':
        state(row,'observed')
        if row.folio.status!='open' or row.folio.reservation.status!='checked_in':raise ValidationError('Guest folio is no longer open.')
        if action=='waive':
            require_manager(roles)
            if row.created_by_id==user.pk:raise PermissionDenied('Independent waiver required.')
            row.status='waived'
        elif action=='link_charge':
            require_write(module,roles)
            line=get(POSOrderLine.objects.filter(pos_check__branch_id=branch,voided_at__isnull=True,recipe_id=row.recipe_id,quantity=row.quantity,pos_check__status='settled'),v.get('line'),'Matching complete POS line required.')
            charge=POSAccountCharge.objects.filter(pos_check=line.pos_check,folio=row.folio,method='room_charge',journal__status='posted',journal__branch_id=branch).first()
            from .folio_settlement import valid_charge
            if not charge or not valid_charge(charge,row.folio) or MinibarObservation.objects.filter(line=line).exists():raise ValidationError('Line must be an unused posted room charge on this folio.')
            row.charge=charge;row.line=line;row.status='charged'
        else:raise ValidationError('Unsupported minibar action.')
    elif module in FACILITY_KINDS:
        if action=='link_event_credit':
            require_manager(roles);state(row,'reserved')
            if module!='events' or not row.customer_id or row.event_authorization_id or row.membership_invoice_id:
                raise ValidationError('An unlinked event booking with a registered customer is required.')
            from .settlement_authorizations import validate_authorization
            a=get(POSSettlementAuthorization.objects.select_for_update().filter(branch_id=branch,
                method='event_charge',status='approved',customer_id=row.customer_id,approved_by__isnull=False),
                v.get('authorization'),'Independently approved event credit for this customer required.')
            start,end=booking_dates(row)
            if a.approved_by_id==a.prepared_by_id or a.starts_on!=start or a.ends_on!=end:
                raise ValidationError('Event credit approval must be independent and cover exactly the booking dates.')
            validate_authorization(a)
            if a.charges.exists() or FacilityBooking.objects.filter(event_authorization=a).exists():
                raise ValidationError('Event credit must be unused and not attached to another booking.')
            row.event_authorization=a
        elif action=='link_membership':
            require_write(module,roles);state(row,'reserved')
            if module!='recreation' or not row.customer_id or row.event_authorization_id or row.membership_invoice_id:
                raise ValidationError('An unlinked recreation booking with a registered customer is required.')
            invoice=get(MembershipInvoice.objects.filter(member__branch_id=branch,member__customer_id=row.customer_id,
                journal__branch_id=branch,journal__status='posted'),v.get('invoice'),'Posted property membership invoice required.')
            if not membership_covers(row,invoice):
                raise ValidationError('Active membership and fully posted payment covering the booking dates required.')
            row.membership_invoice=invoice
        elif action=='assign_customer':
            require_write(module,roles);state(row,'reserved')
            if row.customer_id:raise ValidationError('The registered customer is already assigned.')
            row.customer=get(booking_customers(branch),v.get('customer'),'Registered customer in this property required.')
        elif action=='arrive':
            require_write(module,roles)
            state(row,'reserved')
            if not row.start_at<=timezone.now()<row.end_at:raise ValidationError('Arrival must be within the booked interval.')
            if row.membership_invoice_id and not membership_covers(row,row.membership_invoice):raise ValidationError('Linked membership no longer covers this visit.')
            if row.event_authorization_id and row.event_authorization.status!='approved':raise ValidationError('Linked event credit is no longer approved.')
            if row.facility.bookings.filter(status='in_use').exclude(pk=row.pk).exists():raise ValidationError('Previous session has not released the facility.')
            row.actual_attendees=integer(v.get('actual_attendees'),1)
            if row.actual_attendees>row.facility.capacity:raise ValidationError('Actual attendees exceed capacity.')
            row.status='in_use'
        elif action=='complete':
            require_write(module,roles);state(row,'in_use');row.billing_reference=clean_text(v.get('billing_reference'),120) if v.get('billing_reference') else '';row.status='completed'
        elif action=='cancel':
            require_write(module,roles);state(row,'reserved')
            from apps.finance.event_finance_models import EventAdvance
            if module=='events' and EventAdvance.objects.filter(booking=row).exists():
                raise ValidationError('Event advances require a controlled financial resolution before cancellation.')
            if row.event_authorization_id and (row.event_authorization.status!='closed' or row.event_authorization.charges.exists()):
                raise ValidationError('Finance must close unused event credit before cancellation; existing charges require separate resolution.')
            row.status='cancelled'
        else:raise ValidationError('Unsupported booking action.')
    else:
        if action=='set_retention':
            require_manager(roles);state(row,'held')
            until=day(v.get('retain_until'))
            if until<timezone.localtime(row.found_at).date() or (row.retain_until and until<row.retain_until):
                raise ValidationError('Retention cannot precede discovery or shorten an existing approved hold.')
            row.retain_until=until
            row.retention_policy=clean_text(v.get('retention_policy'),150,8)
        elif action=='request_disposal':
            if FO not in roles:raise PermissionDenied('Front Office Manager must request disposal.')
            state(row,'held')
            if not row.retain_until or not row.retention_policy or timezone.localdate()<=row.retain_until:
                raise ValidationError('The documented retention period must have expired.')
            row.disposal_method=choice(v.get('disposal_method'),('donation','safe_disposal','authority_handover'))
            row.disposal_requested_by=user;row.status='disposal_requested'
        elif action=='approve_disposal':
            require_manager(roles);state(row,'disposal_requested')
            if not row.disposal_requested_by_id or row.disposal_requested_by_id==user.pk:
                raise PermissionDenied('Independent disposal approval required.')
            if not row.retain_until or timezone.localdate()<=row.retain_until:
                raise ValidationError('The documented retention period must have expired.')
            row.disposal_approved_by=user;row.status='disposal_approved'
        elif action=='revoke_disposal':
            if FO not in roles and GM not in roles:raise PermissionDenied('Manager review required.')
            state(row,'disposal_requested','disposal_approved')
            row.disposal_requested_by=None;row.disposal_approved_by=None;row.disposal_method='';row.status='held'
        elif action=='dispose':
            require_write(module,roles);state(row,'disposal_approved')
            if not row.disposal_approved_by_id or row.disposal_approved_by_id==user.pk:
                raise PermissionDenied('Disposal custodian must differ from approver.')
            if not row.retain_until or timezone.localdate()<=row.retain_until:
                raise ValidationError('The documented retention period must have expired.')
            row.disposal_reference=clean_text(v.get('disposal_reference'),150,8)
            row.status='disposed'
        elif action=='verify_claim':
            if FO not in roles:raise PermissionDenied('Front Office Manager must verify the claim.')
            state(row,'held')
            if row.created_by_id==user.pk:raise PermissionDenied('Independent claim verification required.')
            row.claim_reference=clean_text(v.get('claim_reference'),150);row.verified_by=user;row.status='claim_verified'
        elif action=='revoke_claim':
            if FO not in roles and GM not in roles:raise PermissionDenied('Manager review required.')
            state(row,'claim_verified');row.verified_by=None;row.claim_reference='';row.status='held'
        elif action=='return':
            require_write(module,roles);state(row,'claim_verified')
            if row.verified_by_id==user.pk:raise PermissionDenied('Return custodian must differ from claim verifier.')
            row.status='returned'
        elif action=='transfer':
            require_write(module,roles);state(row,'held','claim_verified')
            old=row.custody_location;row.custody_location=clean_text(v.get('custody_location'),150)
            history(row,user,'custody_transfer',note,from_location=old,to_location=row.custody_location)
        else:raise ValidationError('Unsupported lost property action.')
    history(row,user,action,note);row.save();return row
class SupportingDepartment(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request,module):
        emp,roles=scope(request,module);branch=emp.branch_id;q=query(module,branch)
        options={}
        if module in ('maintenance','lost-property'):
            options['rooms']=[dict(id=str(r.pk),label=r.number) for r in Room.objects.filter(branch_id=branch,is_active=True).order_by('number')]
        if module=='maintenance':
            options['assets']=[dict(id=str(a.pk),label=a.tag+' — '+a.name) for a in FixedAsset.objects.filter(branch_id=branch,disposal__isnull=True).order_by('tag')[:500]]
        if module=='minibar':
            options['folios']=[dict(id=str(r.pk),label='Room '+r.reservation.room.number+' · '+r.reservation.reference) for r in GuestFolio.objects.filter(branch_id=branch,status='open',reservation__status='checked_in',reservation__room__branch_id=branch,reservation__room__status='occupied').select_related('reservation__room')]
            options['recipes']=[dict(id=str(r.pk),label=r.name+' · '+r.outlet.name) for r in Recipe.objects.filter(outlet__branch_id=branch,outlet__is_active=True,status='published',is_sub_recipe=False).select_related('outlet').order_by('name')[:500]]
            options['lines']=[dict(id=str(l.pk),label=l.pos_check.reference+' · '+l.item_name_snapshot+' × '+str(l.quantity),folio=str(l.pos_check.account_charge.folio_id),recipe=str(l.recipe_id),quantity=str(l.quantity)) for l in POSOrderLine.objects.filter(pos_check__branch_id=branch,pos_check__account_charge__method='room_charge',pos_check__account_charge__journal__status='posted',pos_check__account_charge__folio__status='open',voided_at__isnull=True).exclude(pk__in=MinibarObservation.objects.filter(branch_id=branch,line__isnull=False).values('line_id')).select_related('pos_check__account_charge')[:500]]
        if module in FACILITY_KINDS:
            options['facilities']=[dict(id=str(r.pk),label=r.name+' · '+str(r.capacity)+' capacity') for r in facility_options(branch,module).order_by('name')]
            options['facility_register']=[dict(id=str(r.pk),name=r.name,kind=r.kind,capacity=r.capacity) for r in facility_options(branch,module).order_by('name')]
        if module in FACILITY_KINDS and can_write(module,roles):
            options['booking_customers']=[dict(id=str(c.pk),label=c.name) for c in booking_customers(branch).order_by('name','pk')[:500]]
        if module=='events' and GM in roles:
            options['event_credits']=[dict(id=str(a.pk),label=a.label+' · '+a.customer.name+' · '+a.starts_on.isoformat()+' to '+a.ends_on.isoformat())
                for a in POSSettlementAuthorization.objects.filter(branch_id=branch,method='event_charge',status='approved',
                    approved_by__isnull=False,customer__is_active=True,charges__isnull=True,facilitybooking__isnull=True)
                    .exclude(prepared_by=F('approved_by')).select_related('customer').order_by('-created_at','pk')[:500]]
        if module=='recreation' and can_write(module,roles):
            options['membership_invoices']=[dict(id=str(i.pk),label=i.member.membership_number+' · '+i.member.customer.name+' · '+i.plan_name+' · '+i.start.isoformat()+' to '+i.end.isoformat())
                for i in MembershipInvoice.objects.filter(member__branch_id=branch,member__is_active=True,member__customer__is_active=True,
                    journal__branch_id=branch,journal__status='posted',plan__branch_id=branch).select_related('member__customer').order_by('-end','pk')[:500]]
        supplies=[]
        if module in ('laundry','minibar'):
            supplies,options['supply_sources']=supply_payload(module,emp,roles)
        # Lost property custody evidence stays within the authorized custody roles and GM.
        related={'maintenance':('room','asset'),'laundry':(),'minibar':('room','recipe','charge'),'events':('facility','customer','event_authorization'),'recreation':('facility','customer','membership_invoice__member__customer','membership_invoice__plan','membership_invoice__journal'),'lost-property':('room',)}[module]
        rows=(q.select_related(*related) if related else q).order_by('-created_at','pk')[:500]
        counts={s:q.filter(status=s).count() for s in q.order_by().values_list('status',flat=True).distinct()}
        response=Response(dict(records=[serial(r,module) for r in rows],count=q.count(),counts=counts,options=options,supplies=supplies,can_write=can_write(module,roles),manager=GM in roles,front_manager=FO in roles))
        response['Cache-Control']='no-store';return response
    @transaction.atomic
    def post(self,request,module):
        emp,roles=scope(request,module);branch=emp.branch_id;v=request.data;action=v.get('action')
        note=clean_text(v.get('note'),250,8)
        Branch.objects.select_for_update().get(pk=branch)
        if action=='record_supply':return record_supply(request,module,emp,roles,v,note)
        if action=='facility':
            require_write(module,roles)
            if module not in FACILITY_KINDS:raise ValidationError('Facility module required.')
            name=clean_text(v.get('name'),120)
            if HotelFacility.objects.filter(branch_id=branch,name__iexact=name).exists():raise ValidationError('Facility name already exists.')
            row=HotelFacility.objects.create(branch_id=branch,name=name,kind=choice(v.get('kind'),FACILITY_KINDS[module]),capacity=integer(v.get('capacity'),1),created_by=request.user)
            return Response(dict(id=str(row.pk),name=row.name),status=201)
        if action=='create':return Response(serial(create(request,module,branch,roles,v,note),module),status=201)
        row=get(query(module,branch).select_for_update(),v.get('id'),'Department record not found in assigned property.')
        return Response(serial(update(request,module,branch,roles,row,action,v,note),module))
