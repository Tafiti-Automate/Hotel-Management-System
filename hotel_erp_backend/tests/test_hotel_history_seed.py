"""The importer must never modify the existing retail branch or leave a partial history."""
import uuid
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.audit_logs.services import record_audit
from apps.audit_logs.models import AuditLog
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerJournal
from apps.inventory.models import Category, InventoryBalance, InventoryBatch, Item, StockLedger, StoreLocation
from apps.organization.models import Hotel
from apps.procurement.models import GoodsReceiptNote, VendorQuotation
from apps.finance.models import SupplierInvoice
from apps.organization.management.commands import seed_hotel_history as seed


@pytest.fixture
def target(db, settings, monkeypatch):
    company=Hotel.objects.create(name='Combined evaluation', currency='UGX')
    hotel=Branch.objects.create(hotel=company,name='Hotel')
    retail=Branch.objects.create(hotel=company,name='Supermarket')
    tenant=uuid.uuid4()
    settings.AXIS_DEPLOYMENT_PROFILE='combined'
    settings.AXIS_COMBINED_BRANCH_SECTORS={str(hotel.pk):'hospitality',str(retail.pk):'retail'}
    monkeypatch.setattr(seed,'verified',lambda:SimpleNamespace(tenant_id=tenant,initial_company_id=company.pk))
    monkeypatch.setattr(seed,'lock_database',lambda:None)
    monkeypatch.setattr(seed,'CATALOGUE',{'Hotel Main Store':('General stores',[('A4 paper','ream',24000)]),
        'Hotel Kitchen Store':('Kitchen supplies',[('Rice','kg',4200)])})
    for name in ('General Manager','Financial Manager','Procurement Manager','Receiving Clerk','Store Keeper','Cost Controller','Department Head','Department Supervisor'):
        Group.objects.get_or_create(name=name)
    record_audit(action='supermarket_history_seeded',entity_type='departments.Branch',entity_id=str(retail.pk),metadata={'synthetic':True})
    store=StoreLocation.objects.create(branch=retail,name='Supermarket Sales Floor')
    category=Category.objects.create(name='Retail products',code='RETAIL')
    item=Item.objects.create(category=category,name='Retail rice',sku='SMK-H-001',unit='kg',reorder_level=10)
    balance=InventoryBalance.objects.create(store=store,item=item,quantity_in_stock=20,weighted_average_cost=3500)
    return hotel,retail,tenant,balance


def run(target,*args,branch=None,tenant=None):
    hotel,retail,tenant_id,_=target
    out=StringIO()
    call_command('seed_hotel_history','--tenant-id',str(tenant or tenant_id),'--branch-id',str(branch or hotel.pk),
                 '--days','2',*args,stdout=out)
    return out.getvalue()


def test_preview_and_rehearsal_leave_no_records(target):
    assert 'preview_only' in run(target)
    assert not Item.objects.filter(sku__startswith=seed.PREFIX).exists()
    assert 'ROLLED BACK' in run(target,'--rehearse','--confirm-synthetic','--confirm-isolated')
    assert not LedgerJournal.objects.filter(branch=target[0]).exists()
    assert not Item.objects.filter(sku__startswith=seed.PREFIX).exists()
    assert not get_user_model().objects.filter(username__startswith='hotel.history.').exists()


def test_reconciled_import_is_repeat_safe_and_preserves_retail(target):
    hotel,retail,_,balance=target
    assert 'CREATED AND RECONCILED' in run(target,'--apply','--confirm-synthetic','--confirm-isolated')
    assert GoodsReceiptNote.objects.filter(purchase_order__requisition__branch=hotel,status='posted').count()==4
    assert VendorQuotation.objects.filter(requisition__branch=hotel).count()==12
    assert SupplierInvoice.objects.filter(purchase_order__requisition__branch=hotel,status=SupplierInvoice.STATUS_MATCHED).count()==4
    assert LedgerJournal.objects.filter(branch=hotel,status='posted').count()==9
    assert not LedgerJournal.objects.filter(branch=retail).exists()
    balance.refresh_from_db()
    assert balance.quantity_in_stock==Decimal('20') and balance.weighted_average_cost==Decimal('3500')
    assert not get_user_model().objects.filter(username__startswith='hotel.history.',is_active=True).exists()
    assert AuditLog.objects.filter(action=seed.ACTION,entity_id=str(hotel.pk),metadata__synthetic=True).count()==1
    assert 'already exists' in run(target,'--apply','--confirm-synthetic','--confirm-isolated')
    assert GoodsReceiptNote.objects.filter(purchase_order__requisition__branch=hotel).count()==4
    assert LedgerJournal.objects.filter(branch=hotel).count()==9


def test_refuses_wrong_tenant_or_retail_or_unconfirmed_write(target):
    with pytest.raises(CommandError,match='Tenant mismatch'):
        run(target,tenant=uuid.uuid4())
    with pytest.raises(CommandError,match='Tenant mismatch'):
        run(target,branch=target[1].pk)
    with pytest.raises(CommandError,match='Both'):
        run(target,'--apply')
    assert not Item.objects.filter(sku__startswith=seed.PREFIX).exists()


def test_reject_existing_hotel_stock(target):
    hotel=target[0]
    store=StoreLocation.objects.create(branch=hotel,name='Hotel Main Store')
    InventoryBalance.objects.create(store=store,item=target[3].item,quantity_in_stock=1)
    with pytest.raises(CommandError,match='Existing operations'):
        run(target,'--apply','--confirm-synthetic','--confirm-isolated')


def test_failed_reconciliation_rolls_back_everything(target,monkeypatch):
    def fail(*args,**kwargs):
        raise CommandError('forced reconciliation failure')
    monkeypatch.setattr(seed.Command,'reconcile',fail)
    with pytest.raises(CommandError,match='forced reconciliation failure'):
        run(target,'--apply','--confirm-synthetic','--confirm-isolated')
    assert not Item.objects.filter(sku__startswith=seed.PREFIX).exists()
    assert not GoodsReceiptNote.objects.filter(purchase_order__requisition__branch=target[0]).exists()
    assert not AuditLog.objects.filter(action=seed.ACTION).exists()


"""Rehearsal and committed accommodation history must use the actual hotel workflows."""
from io import StringIO
from types import SimpleNamespace
import pytest
from django.core.management import call_command
from apps.accounts.management.commands import provision_hotel_staff as staff
from apps.organization.management.commands import seed_hotel_front_office as front
from apps.hospitality.models import Room, Reservation, AccommodationNight, GuestCheckout, HousekeepingTask
from apps.finance.ledger_models import LedgerJournal



def test_full_accommodation_lifecycle(target, monkeypatch):
    hotel, retail, tenant, balance = target
    call_command('setup_hotel_roles', verbosity=0)
    marker = SimpleNamespace(tenant_id=tenant, initial_company_id=hotel.hotel_id)
    for command in (staff, front):
        monkeypatch.setattr(command, 'verified', lambda: marker)
        monkeypatch.setattr(command, 'lock_database', lambda: None)
    monkeypatch.setattr(front, 'ROOM_CLASSES', (('STD', 'Standard Double', 2, 118000, 2),))
    run(target, '--apply', '--confirm-isolated', '--confirm-synthetic')
    args = ('--tenant-id', str(tenant), '--branch-id', str(hotel.pk))
    roles = ('manager', 'finance', 'receptionist', 'housekeeping', 'housekeeper')
    call_command('provision_hotel_staff', *args, '--apply', '--confirm-isolated',
                 *[v for role in roles for v in ('--role', role)], stdout=StringIO())
    def populate(*extra):
        out = StringIO()
        call_command('seed_hotel_front_office', *args, '--arrivals-per-day', '1', *extra, stdout=out)
        return out.getvalue()
    flags = ('--confirm-isolated', '--confirm-synthetic')
    assert 'preview_only' in populate()
    assert 'ROLLED BACK' in populate('--rehearse', *flags)
    assert not Room.objects.filter(branch=hotel).exists()
    assert 'CREATED AND RECONCILED' in populate('--apply', *flags)
    count = Reservation.objects.filter(branch=hotel, status='checked_out').count()
    assert count >= 1
    assert AccommodationNight.objects.filter(folio__branch=hotel, journal__status='posted').count() >= count
    assert GuestCheckout.objects.filter(folio__branch=hotel).count() == count
    assert HousekeepingTask.objects.filter(room__branch=hotel, status='inspected').count() == count
    assert not Room.objects.filter(branch=retail).exists()
    assert not LedgerJournal.objects.filter(branch=retail).exists()
    assert 'already exists' in populate('--apply', *flags)
    assert Reservation.objects.filter(branch=hotel).count() == count


def test_current_work_queues_preserve_history_and_scope(target, monkeypatch):
    from apps.organization.management.commands import seed_hotel_work_queues as queues
    from apps.procurement.models import PurchaseOrder
    from apps.inventory.models import StoreRequisition
    from apps.finance.models import SupplierInvoice
    from core.constants.choices import POStatus
    from rest_framework.test import APIClient

    hotel, retail, tenant, balance = target
    call_command("setup_hotel_roles", verbosity=0)
    marker = SimpleNamespace(tenant_id=tenant, initial_company_id=hotel.hotel_id)
    for command in (staff, queues):
        monkeypatch.setattr(command, "verified", lambda: marker)
        monkeypatch.setattr(command, "lock_database", lambda: None)
    run(target, "--apply", "--confirm-isolated", "--confirm-synthetic")
    args = ("--tenant-id", str(tenant), "--branch-id", str(hotel.pk))
    flags = ("--confirm-isolated", "--confirm-synthetic")
    call_command("provision_hotel_staff", *args, "--apply", "--confirm-isolated",
        *[v for role in queues.REQUIRED for v in ("--role", role)], stdout=StringIO())
    histories = dict(GoodsReceiptNote.objects.filter(purchase_order__requisition__branch=hotel).values_list("pk", "received_by_id"))
    assert len(histories) == 4
    def populate(*opts):
        output = StringIO()
        call_command("seed_hotel_work_queues", *args, *opts, stdout=output)
        return output.getvalue()
    assert "preview_only" in populate()
    assert "ROLLED BACK" in populate("--rehearse", *flags)
    assert GoodsReceiptNote.objects.filter(purchase_order__requisition__branch=hotel).count() == 4
    assert "CREATED AND RECONCILED" in populate("--apply", *flags)
    assert dict(GoodsReceiptNote.objects.filter(pk__in=histories).values_list("pk","received_by_id")) == histories
    receiver = get_user_model().objects.get(username=staff.PREFIX+"receiving")
    assert GoodsReceiptNote.objects.filter(received_by=receiver.employee_profile, status="posted").count() == 2
    assert PurchaseOrder.objects.filter(requisition__branch=hotel, status=POStatus.ISSUED).count() == 2
    api = APIClient()
    api.force_authenticate(receiver)
    response = api.get("/api/v1/requisitions/workspace/?stage=receipt")
    assert response.status_code == 200, response.data
    assert len(response.data["orders"]) == 2
    assert len(response.data["receipts"]) == 2
    assert StoreRequisition.objects.filter(requested_by__user__username=staff.PREFIX+"supervisor").count()==6
    assert SupplierInvoice.objects.filter(created_by__username=staff.PREFIX+"payables").count()==2
    assert not PurchaseOrder.objects.filter(requisition__branch=retail).exists()
    assert "already exist" in populate("--apply", *flags)
    assert GoodsReceiptNote.objects.filter(received_by=receiver.employee_profile).count() == 2
