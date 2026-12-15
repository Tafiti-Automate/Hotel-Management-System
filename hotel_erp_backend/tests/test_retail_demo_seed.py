from datetime import timedelta
from unittest.mock import patch
from uuid import UUID
from decimal import Decimal as D
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from apps.organization.models import Hotel,TenantInstallation
from apps.departments.models import Branch,Department
from apps.employees.models import Employee
from apps.inventory.models import Item,StockLedger,RetailOffer,InventoryBalance
from apps.finance.ledger_models import LedgerJournal
from apps.organization.management.commands import seed_retail_demo as seed

ID='12345678-1234-1234-1234-123456789abc'

@pytest.mark.django_db
@override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview',AXIS_INDUSTRY_MODULES=('core','retail_catalogue','retail_checkout','retail_returns','retail_devices'),AXIS_RETAIL_CASH_PILOT=True,AXIS_RETAIL_CASH_PAYMENT_METHOD='Fictional demo cash')
def test_seed_isolated_cashier_and_opening_stock(monkeypatch):
    company=Hotel.objects.create(name=seed.COMPANY)
    branch=Branch.objects.create(hotel=company,name='Main')
    dept=Department.objects.create(name='Administration')
    User=get_user_model()
    admin=User.objects.create_user(username='tenant-admin',employee_code='AXIS-ADMIN',password='Unique-Admin-Test-123!')
    for role in ('Cashier','Cost Controller','Financial Manager','General Manager'):Group.objects.get_or_create(name=role)
    Employee.objects.create(user=admin,branch=branch,department=dept,designation='Admin')
    marker=TenantInstallation.objects.create(tenant_id=ID,hostname='retail.example.test',profile='retail_preview',initial_company_id=company.pk,initial_admin_username=admin.username)
    monkeypatch.setattr(seed,'verified',lambda:marker)
    monkeypatch.setattr(seed,'lock_database',lambda:None)
    with pytest.raises(CommandError):call_command('seed_retail_demo',tenant_id=ID)
    with patch('getpass.getpass',return_value='Unique-Demo-Cashier-941!'):call_command('seed_retail_demo',tenant_id=ID,confirm_fictional=True)
    cashier=User.objects.get(username=seed.CASHIER)
    assert cashier.must_change_password and not cashier.is_superuser
    assert cashier.groups.filter(name='Cashier').exists()
    assert Item.objects.count()==44 and RetailOffer.objects.count()==44 and StockLedger.objects.count()==44
    total=sum((x.quantity_in_stock*x.weighted_average_cost for x in InventoryBalance.objects.all()),D('0'))
    journal=LedgerJournal.objects.get(is_opening=True,status='posted')
    assert journal.lines.get(account__code='inventory').debit==total
    old=cashier.password
    call_command('seed_retail_demo',tenant_id=ID,confirm_fictional=True)
    cashier.refresh_from_db();assert cashier.password==old
    client=APIClient()
    login='/api/v1/auth/login/'
    credentials={'username':seed.CASHIER,'password':'Unique-Demo-Cashier-941!'}
    assert client.post(login,credentials,format='json').status_code==409
    assert client.post(login,dict(credentials,new_password='Another-Unique-Pass-745!',confirmation='Another-Unique-Pass-745!'),format='json').status_code==200
    response=client.post(login,dict(credentials,password='Another-Unique-Pass-745!'),format='json')
    assert response.status_code==200,response.data
    client.credentials(HTTP_AUTHORIZATION='Token '+response.data['token'])
    root='/api/v1/retail-catalogue/'
    stores=client.get(root).data['stores'];assert len(stores)==1
    store=stores[0]['id'];catalog=client.get(root,{'store':store,'barcode':'10000001'})
    assert catalog.status_code==200 and catalog.data['count']==1
    offer=RetailOffer.objects.get(item__sku='DEMO-0001')
    basket={'store':store,'lines':[{'offer':str(offer.pk),'quantity':'1'}]}
    quote=client.post('/api/v1/retail-checkout/quote/',basket,format='json')
    assert quote.status_code==200,quote.data
    assert D(quote.data['gross'])==D('4500')
    till=client.post('/api/v1/retail-checkout/tills/',{'store':store,'opening_float':'50000'},format='json')
    assert till.status_code==201,till.data
    from uuid import uuid4
    sale=client.post('/api/v1/retail-checkout/cash/',dict(basket,till=till.data['id'],request_key=str(uuid4()),fingerprint=quote.data['fingerprint'],tendered='5000',confirmed=True),format='json')
    assert sale.status_code==201,sale.data
    assert InventoryBalance.objects.get(item=offer.item).quantity_in_stock==99
