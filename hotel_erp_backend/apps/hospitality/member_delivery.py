"""Controlled membership and delivery workflows. No payment gateway or cash till bypass."""
import uuid
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Sum, Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.ledger_service import prepare_journal
from apps.inventory.models import StoreLocation
from apps.materials_control.models import OutletAssignment
from .models import (POSMembership, POSCheck, MemberVisit, MembershipPlan, MembershipInvoice,
    MembershipReceipt, DeliveryClient, DeliveryOrder)
from .services import assigned_employee, register_pos_member
from apps.finance.pos_sales_reports import settlement, employee_name

ZERO=Decimal('0.00')
FINANCE=('Financial Manager','General Manager')
MEMBERSHIP_ROLES=FINANCE+('Front Office Manager','Receptionist')
DELIVERY_ROLES=FINANCE+('Bar Supervisor',)
def roles(user,names):
    return not user.is_superuser and user.groups.filter(name__in=names).exists()
def scope(request,allowed):
    if not roles(request.user,allowed):
        raise PermissionDenied('Assigned operational role required.')
    return assigned_employee(request.user)
def validated(serializer,request):
    form=serializer(data=request.data);form.is_valid(raise_exception=True);return form.validated_data
def response(data,status=200):
    result=Response(data,status=status);result['Cache-Control']='no-store';return result
def bounded(q):
    rows=list(q[:5001])
    if len(rows)>5000:raise ValidationError('More than 5,000 records; use a narrower operational register.')
    return rows
def lookup(q,pk,message):
    row=q.filter(pk=pk).first()
    if row is None:raise NotFound(message)
    return row
def amount(q):
    return q.aggregate(total=Sum('amount'))['total'] or ZERO
def member_label(m):
    return m.membership_number+' · '+m.customer.name
def paid_amount(invoice,end=None):
    q=invoice.receipts.filter(journal__status='posted')
    if end:q=q.filter(journal__business_date__lte=end)
    return amount(q)
def finance_account(branch,code,kind,cash=False):
    a=LedgerAccount.objects.filter(branch_id=branch,code=code,kind=kind,is_cash=cash,is_active=True).first()
    if not a:raise ValidationError('Select active, correctly classified property ledger accounts.')
    return a
def create_journal(actor,branch,source,day,evidence,lines,cash_activity=''):
    if day>timezone.localdate():raise ValidationError('Future financial postings are not allowed.')
    opening=LedgerJournal.objects.filter(branch_id=branch,is_opening=True,status='posted').first()
    if not opening or day<=opening.business_date:raise ValidationError('A posted opening balance before the business date is required.')
    try:return prepare_journal(actor=actor,branch_id=branch,source_key=source,business_date=day,evidence=evidence,lines=lines,cash_activity=cash_activity)
    except DjangoValidationError as exc:raise ValidationError(exc.messages) from exc

class MemberInput(serializers.Serializer):
    name=serializers.CharField(max_length=200)
    membership_number=serializers.CharField(max_length=40)
    phone=serializers.CharField(max_length=30,required=False,allow_blank=True,default='')
    email=serializers.EmailField(required=False,allow_blank=True,default='')
    notes=serializers.CharField(max_length=250,required=False,allow_blank=True,default='')

class VisitInput(serializers.Serializer):
    member=serializers.UUIDField()
    outlet=serializers.UUIDField()
class IdInput(serializers.Serializer):
    id=serializers.UUIDField()
class PlanInput(serializers.Serializer):
    name=serializers.CharField(max_length=100)
    fee=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    duration_days=serializers.IntegerField(min_value=1,max_value=3660)
class InvoiceInput(serializers.Serializer):
    member=serializers.UUIDField()
    plan=serializers.UUIDField()
    start=serializers.DateField()
    due=serializers.DateField()
    business_date=serializers.DateField()
    receivable=serializers.CharField(max_length=50,required=False,allow_blank=True,default='')
    deferred=serializers.CharField(max_length=50,required=False,allow_blank=True,default='')
    evidence=serializers.CharField(min_length=12,max_length=500)
class ReceiptInput(serializers.Serializer):
    invoice=serializers.UUIDField()
    reference=serializers.CharField(max_length=100)
    amount=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    method=serializers.ChoiceField(choices=('bank','mobile_money','card'))
    business_date=serializers.DateField()
    account=serializers.CharField(max_length=50,required=False,allow_blank=True,default='')
    evidence=serializers.CharField(min_length=12,max_length=500)
    verified=serializers.BooleanField()
class DeliveryClientInput(serializers.Serializer):
    name=serializers.CharField(max_length=180)
    phone=serializers.CharField(max_length=30)
    address=serializers.CharField(max_length=500)
    def validate_phone(self,value):
        from core.phone_validation import normalize_contact_phone
        return normalize_contact_phone(value, allow_blank=False)
class DeliveryInput(serializers.Serializer):
    check=serializers.UUIDField()
    client=serializers.UUIDField()
    address=serializers.CharField(max_length=500,required=False,allow_blank=True)
class DeliveryAction(serializers.Serializer):
    id=serializers.UUIDField()
    driver=serializers.CharField(max_length=100,required=False,allow_blank=True)
    note=serializers.CharField(max_length=250,required=False,allow_blank=True)

def invoice_row(i):
    posted=i.journal.status=='posted'
    paid=paid_amount(i)
    return dict(id=str(i.pk),member=member_label(i.member),plan=i.plan_name,start=i.start.isoformat(),end=i.end.isoformat(),due=i.due.isoformat(),
        amount=str(i.amount),paid=str(paid),balance=str(i.amount-paid) if posted else None,status=i.journal.status,journal=str(i.journal_id))

class MembershipCentre(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        employee=scope(request,MEMBERSHIP_ROLES);branch=employee.branch_id
        members=POSMembership.objects.filter(branch_id=branch).select_related('customer').order_by('membership_number')
        outlets=StoreLocation.objects.filter(branch_id=branch,is_active=True)
        finance=roles(request.user,FINANCE)
        # Front office attendance is property-scoped. Billing data is Finance/GM only.
        visits=MemberVisit.objects.filter(member__branch_id=branch,outlet__branch_id=branch).select_related('member__customer','outlet').order_by('-checked_in')
        result=dict(members=[dict(id=str(m.pk),name=member_label(m),active=m.is_active) for m in bounded(members)],
          outlets=[dict(id=str(o.pk),name=o.name) for o in outlets.order_by('name')],
          visits=[dict(id=str(v.pk),member=member_label(v.member),outlet=v.outlet.name,checked_in=v.checked_in.isoformat(),checked_out=v.checked_out.isoformat() if v.checked_out else None) for v in bounded(visits)],
          plans=[],invoices=[],receipts=[])
        if finance:
            result['plans']=[dict(id=str(x.pk),name=x.name,fee=str(x.fee),duration_days=x.duration_days,active=x.active) for x in bounded(MembershipPlan.objects.filter(branch_id=branch).order_by('name'))]
            result['invoices']=[invoice_row(x) for x in bounded(MembershipInvoice.objects.filter(member__branch_id=branch,journal__branch_id=branch).select_related('member__customer','journal').order_by('-journal__business_date','pk'))]
            result['receipts']=[dict(id=str(x.pk),member=member_label(x.invoice.member),reference=x.reference,amount=str(x.amount),method=x.method,date=x.journal.business_date.isoformat(),status=x.journal.status) for x in bounded(MembershipReceipt.objects.filter(branch_id=branch,invoice__member__branch_id=branch,journal__branch_id=branch).select_related('invoice__member__customer','journal').order_by('-journal__business_date','pk'))]
        return response(result)
    @transaction.atomic
    def post(self,request):
        employee=scope(request,MEMBERSHIP_ROLES);branch=employee.branch_id
        Branch.objects.select_for_update().get(pk=branch)
        action=request.data.get('action')
        if action=='register':
            if not roles(request.user,('Front Office Manager','Receptionist','Financial Manager')):raise PermissionDenied('Member registration role required.')
            row=register_pos_member(request.user,**validated(MemberInput,request))
        elif action=='check-in':
            v=validated(VisitInput,request)
            m=lookup(POSMembership.objects.filter(branch_id=branch,is_active=True),v['member'],'Active member not found.')
            o=lookup(StoreLocation.objects.filter(branch_id=branch,is_active=True),v['outlet'],'Outlet not found.')
            existing=MemberVisit.objects.filter(member=m,checked_out__isnull=True).first()
            if existing:raise ValidationError('Member already has an open attendance visit.')
            row=MemberVisit.objects.create(member=m,outlet=o,entered_by=employee)
        elif action=='check-out':
            v=validated(IdInput,request)
            row=lookup(MemberVisit.objects.select_for_update().filter(member__branch_id=branch,outlet__branch_id=branch),v['id'],'Visit not found.')
            if row.checked_out:raise ValidationError('Visit is already closed.')
            row.checked_out=timezone.now();row.exited_by=employee;row.save(update_fields=['checked_out','exited_by'])
        else:
            if not roles(request.user,('Financial Manager',)):raise PermissionDenied('Financial Manager required for billing preparation.')
            if action=='plan':
                v=validated(PlanInput,request)
                if MembershipPlan.objects.filter(branch_id=branch,name__iexact=v['name']).exists():raise ValidationError('Plan name already exists.')
                row=MembershipPlan.objects.create(branch_id=branch,**v)
            elif action=='invoice':
                v=validated(InvoiceInput,request)
                member=lookup(POSMembership.objects.filter(branch_id=branch,is_active=True),v['member'],'Active member not found.')
                plan=lookup(MembershipPlan.objects.filter(branch_id=branch,active=True),v['plan'],'Active plan not found.')
                end=v['start']+timedelta(days=plan.duration_days-1)
                if v['due']<v['business_date'] or v['business_date']>end:raise ValidationError('Verify invoice, coverage and due dates.')
                if MembershipInvoice.objects.filter(member=member,start__lte=end,end__gte=v['start']).exists():raise ValidationError('Existing membership invoice overlaps this coverage period.')
                from apps.finance.operational_mapping import resolved_account
                ar=finance_account(branch,resolved_account(branch,'membership_invoice','receivable',v['receivable']),'asset')
                deferred=finance_account(branch,resolved_account(branch,'membership_invoice','deferred',v['deferred']),'liability')
                key=uuid.uuid4()
                j=create_journal(request.user,branch,'member-invoice:'+str(key),v['business_date'],f'Member {member.membership_number}; {plan.name}; {v["start"]} to {end}; '+v['evidence'],[(ar.code,plan.fee,ZERO),(deferred.code,ZERO,plan.fee)])
                row=MembershipInvoice.objects.create(id=key,member=member,plan=plan,plan_name=plan.name,amount=plan.fee,start=v['start'],end=end,due=v['due'],receivable=ar,deferred=deferred,journal=j)
            elif action=='receipt':
                v=validated(ReceiptInput,request)
                if not v['verified']:raise ValidationError('Verify actual external funds and confirm no previous posting.')
                invoice=lookup(MembershipInvoice.objects.select_for_update().filter(member__branch_id=branch,journal__status='posted',journal__branch_id=branch),v['invoice'],'Posted invoice not found.')
                if v['business_date']<invoice.journal.business_date:raise ValidationError('Payment date cannot precede invoice.')
                if amount(invoice.receipts.all())+v['amount']>invoice.amount:raise ValidationError('Payment exceeds unallocated balance, including pending receipts.')
                reference=v['reference'].strip().upper()
                from .models import FolioSettlement, POSElectronicEvidence, ElectronicClearingPayout, CustomerCreditReceipt
                from apps.finance.event_finance_models import EventAdvance
                if EventAdvance.objects.filter(booking__branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Reference already used for an event advance.')
                if CustomerCreditReceipt.objects.filter(branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Reference already used for a customer credit receipt.')
                if ElectronicClearingPayout.objects.filter(branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Reference already used for an electronic clearing payout.')
                if POSElectronicEvidence.objects.filter(pos_check__branch_id=branch,reference__iexact=reference,status__in=('pending','matched','settled')).exists():raise ValidationError('Reference already recorded as POS electronic evidence.')
                if FolioSettlement.objects.filter(branch_id=branch,reference__iexact=reference,deposit__isnull=True).exists():raise ValidationError('Reference already used for a guest payment.')
                if MembershipReceipt.objects.filter(branch_id=branch,reference=reference).exists():raise ValidationError('Payment reference already used.')
                from apps.finance.operational_mapping import resolved_account
                bank=finance_account(branch,resolved_account(branch,'membership_'+v['method'],'cash',v['account']),'asset',cash=True)
                key=uuid.uuid4()
                j=create_journal(request.user,branch,'member-receipt:'+str(key),v['business_date'],f'Verified {v["method"]} receipt {reference}; member {invoice.member.membership_number}; '+v['evidence'],[(bank.code,v['amount'],ZERO),(invoice.receivable.code,ZERO,v['amount'])],cash_activity='operating')
                row=MembershipReceipt.objects.create(id=key,invoice=invoice,branch_id=branch,reference=reference,amount=v['amount'],method=v['method'],journal=j)
            else:raise ValidationError('Unknown membership action.')
        return response({'id':str(row.pk)},201)

def validate_membership_post(journal):
    if journal.source_key.startswith('member-invoice:'):
        invoice=MembershipInvoice.objects.filter(journal=journal,member__branch_id=journal.branch_id,plan__branch_id=journal.branch_id).first()
        if not invoice:raise DjangoValidationError('Membership invoice linkage missing.')
    else:
        receipt=MembershipReceipt.objects.filter(journal=journal,branch_id=journal.branch_id,invoice__member__branch_id=journal.branch_id).select_related('invoice__journal').first()
        if not receipt or receipt.invoice.journal.status!='posted' or receipt.invoice.journal.branch_id!=journal.branch_id:
            raise DjangoValidationError('Posted membership invoice linkage required.')
        if paid_amount(receipt.invoice)+receipt.amount>receipt.invoice.amount:
            raise DjangoValidationError('Payment exceeds posted membership balance.')

def delivery_checks(branch,outlet_ids):
    return POSCheck.objects.filter(branch_id=branch,outlet__branch_id=branch,outlet_id__in=outlet_ids)
def delivery_row(r):
    return dict(id=str(r.pk),check=r.pos_check.reference,outlet=r.pos_check.outlet.name,client=r.client.name,address=r.address,status=r.status,driver=r.driver,created=r.created_at.isoformat(),
        dispatched=r.dispatched_at.isoformat() if r.dispatched_at else None,delivered=r.delivered_at.isoformat() if r.delivered_at else None,note=r.note)
class DeliveryCentre(APIView):
    permission_classes=[IsAuthenticated]
    def outlets(self,request,employee):
        q=StoreLocation.objects.filter(branch_id=employee.branch_id,is_active=True)
        if not roles(request.user,FINANCE):
            q=q.filter(pk__in=OutletAssignment.objects.filter(employee=employee,is_active=True).values('outlet_id'))
        return q
    def get(self,request):
        employee=scope(request,DELIVERY_ROLES);branch=employee.branch_id
        outlets=self.outlets(request,employee)
        checks=delivery_checks(branch,outlets.values('pk'))
        clients=DeliveryClient.objects.filter(branch_id=branch).order_by('name')
        if not outlets.exists():clients=clients.none()
        return response(dict(clients=[dict(id=str(c.pk),name=c.name,phone=c.phone,address=c.address) for c in bounded(clients)],
          checks=[dict(id=str(c.pk),name=c.reference+' · '+c.outlet.name+' · '+c.status) for c in bounded(checks.filter(status__in=('open','settled'),reservation__isnull=True,pos_reservation__isnull=True,table__isnull=True,table_reference='',delivery_order__isnull=True).select_related('outlet').order_by('-created_at'))],
          orders=[delivery_row(r) for r in bounded(DeliveryOrder.objects.filter(pos_check__in=checks,client__branch_id=branch).select_related('pos_check__outlet','client').order_by('-created_at'))]))
    @transaction.atomic
    def post(self,request):
        employee=scope(request,DELIVERY_ROLES);branch=employee.branch_id
        if not roles(request.user,('Bar Supervisor',)):raise PermissionDenied('Assigned Bar Supervisor required to manage dispatch.')
        Branch.objects.select_for_update().get(pk=branch)
        outlets=self.outlets(request,employee)
        if not outlets.exists():raise PermissionDenied('Active outlet assignment required.')
        action=request.data.get('action')
        if action=='client':
            v=validated(DeliveryClientInput,request)
            # Older deliveries stored digits only, including Uganda local format.
            # Recognize their equivalent canonical numbers without rewriting them.
            canonical=v["phone"]
            aliases={canonical, canonical.lstrip("+"), "00"+canonical.lstrip("+")}
            if canonical.startswith("+256"):
                aliases.update({"0"+canonical[4:], canonical[4:]})
            if DeliveryClient.objects.filter(branch_id=branch,phone__in=aliases).exists():
                raise ValidationError({'phone':'Client phone already registered; use existing client.'})
            row=DeliveryClient.objects.create(branch_id=branch,**v)
        elif action=='order':
            v=validated(DeliveryInput,request)
            check=lookup(delivery_checks(branch,outlets.values('pk')).select_for_update(of=('self',)),v['check'],'Assigned POS check not found.')
            if check.status not in ('open','settled') or check.reservation_id or check.pos_reservation_id or check.table_id or check.table_reference:
                raise ValidationError('Use a separate walk-in POS check without a room or table booking.')
            if DeliveryOrder.objects.filter(pos_check=check).exists():raise ValidationError('Delivery already registered for this check.')
            client=lookup(DeliveryClient.objects.filter(branch_id=branch),v['client'],'Delivery client not found.')
            row=DeliveryOrder.objects.create(pos_check=check,client=client,address=v.get('address') or client.address,created_by=employee,updated_by=employee)
        elif action in ('dispatch','deliver','cancel'):
            v=validated(DeliveryAction,request)
            row=lookup(DeliveryOrder.objects.select_for_update(of=('self',)).filter(pos_check__in=delivery_checks(branch,outlets.values('pk')),client__branch_id=branch),v['id'],'Assigned delivery not found.')
            check=POSCheck.objects.select_for_update().get(pk=row.pos_check_id)
            if action=='dispatch':
                if row.status!='pending' or not v.get('driver'):raise ValidationError('Pending delivery and driver name required.')
                if check.reservation_id or check.pos_reservation_id or check.table_id or check.table_reference:
                    raise ValidationError('Delivery check cannot be assigned to a room or table.')
                cash,charge=settlement(check)
                if not cash and not(charge and charge.method=='credit_sale'):
                    raise ValidationError('Settle the POS check using cash or approved credit before dispatch; COD is not supported.')
                if cash and getattr(cash,'reversal',None) and cash.reversal.status!='rejected':raise ValidationError('Resolve the cash reversal before dispatch.')
                row.status='dispatched';row.driver=v['driver'];row.dispatched_at=timezone.now();row.dispatched_by=employee
            elif action=='deliver':
                if row.status!='dispatched' or not v.get('note'):raise ValidationError('Dispatched delivery and delivery confirmation note required.')
                row.status='delivered';row.delivered_at=timezone.now();row.delivered_by=employee
            else:
                if row.status!='pending' or not v.get('note'):raise ValidationError('Only pending deliveries can be cancelled; reason required.')
                row.status='cancelled';row.cancelled_at=timezone.now();row.cancelled_by=employee
            row.updated_by=employee;row.note=v.get('note','');row.save()
        else:raise ValidationError('Unknown delivery action.')
        return response({'id':str(row.pk)},201)
