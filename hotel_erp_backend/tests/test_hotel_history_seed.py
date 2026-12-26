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
