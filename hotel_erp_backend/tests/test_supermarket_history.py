"""Import safety and end-to-end historical retail posting on disposable SQLite."""
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from decimal import Decimal as D

import pytest
from django.core.management import call_command, CommandError
from django.test import override_settings
from django.conf import settings
from django.utils import timezone
from apps.audit_logs.models import AuditLog
from apps.finance.ledger_models import LedgerJournal
from apps.inventory.models import InventoryBalance, RetailOffer
from apps.organization.models import Hotel
from apps.sales.models import RetailCashSale, RetailTill
from apps.finance.models import SupplierInvoice, CashFlow
from apps.organization.management.commands import seed_supermarket_history as history
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_supermarket_history_isolated_native_and_idempotent(operational_context):
    c = operational_context
    branch, store = c['a'], c['outlet_a']
    company = Hotel.objects.create(name='History integration company')
    branch.hotel = company
    branch.name = 'Supermarket'
    branch.save()
    store.name = 'Supermarket Sales Floor'
    store.save()
    for username, role in history.ROLES.values():
        _, emp = c['staff'](role, username, branch)
        if role == 'Cashier':
            from apps.materials_control.models import OutletAssignment
            OutletAssignment.objects.create(employee=emp, outlet=store, is_active=True)
    marker = SimpleNamespace(tenant_id=uuid4(), initial_company_id=company.pk)
    opts = dict(tenant_id=str(marker.tenant_id), branch_id=str(branch.pk), days=5,
                receipts_per_day=1, stdout=StringIO())
    with override_settings(AXIS_DEPLOYMENT_PROFILE='combined',
                           AXIS_COMBINED_BRANCH_SECTORS={str(branch.pk):'retail', str(c['b'].pk):'hospitality'},
                           AXIS_INDUSTRY_MODULES=('core','hospitality','retail_catalogue','retail_checkout'),
                           AXIS_RETAIL_CASH_PILOT=False, AXIS_RETAIL_FEFO_PILOT=False,
                           AXIS_RETAIL_REFUND_PILOT=False, AXIS_RETAIL_STOCK_RECOVERY=False), \
            patch.object(history, 'verified', return_value=marker), patch.object(history, 'lock_database'):
        with pytest.raises(CommandError, match='confirm-synthetic'):
            call_command('seed_supermarket_history', **opts)
        assert not RetailOffer.objects.exists()
        call_command('seed_supermarket_history', confirm_synthetic=True, **opts)
        count = RetailCashSale.objects.count()
        assert count >= 5
        assert RetailOffer.objects.filter(store=store).count()==sum(map(len,history.PRODUCTS.values()))
        assert not InventoryBalance.objects.filter(store=c['outlet_b']).exists()
        assert not LedgerJournal.objects.filter(branch=c['b']).exists()
        assert RetailTill.objects.filter(store=store,status='closed').count()==5
        assert SupplierInvoice.objects.filter(status='matched').count()==2
        assert not RetailCashSale.objects.exclude(journal__status='posted').exists()
        assert min(CashFlow.objects.filter(store=store).values_list('date',flat=True)) == timezone.localdate()-__import__('datetime').timedelta(days=4)
        assert AuditLog.objects.filter(action=history.ACTION, entity_id=str(branch.pk),metadata__synthetic=True).count()==1
        assert AuditLog.objects.filter(action='retail_cash_recorded',metadata__synthetic=True).count()==count
        assert settings.AXIS_RETAIL_CASH_PILOT is False
        call_command('seed_supermarket_history', confirm_synthetic=True, **opts)
        assert RetailCashSale.objects.count()==count
