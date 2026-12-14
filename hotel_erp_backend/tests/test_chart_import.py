from io import BytesIO
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.exceptions import ValidationError
from apps.finance.chart_import import parse_rows
from apps.finance.ledger_models import LedgerAccount, LedgerAccountGroup, LedgerJournal, ChartImport
from .test_hospitality_api import operational_context

def fixture_rows():
    return [
        ['Hotel chart'],
        ['Ledger Code','Account Name','Type','Closing Balance (UGX)'],
        ['', 'Assets','Group',999999],
        ['', '\u00a0'*4+'Bank & Cash Accounts','User Group',999999],
        ['12001','\u00a0'*8+'Bank','Ledger',123456],
        ['', 'Incomes','Group',999999],
        ['30001','\u00a0'*4+'Room sales','Ledger',654321],
        ['30001','\u00a0'*4+'Bar sales','Ledger',0],
        ['', '\u00a0'*4+'Other sales','Ledger',100],
    ]

def test_parse_hierarchy_and_exceptions_without_balances():
    groups,rows=parse_rows(fixture_rows())
    assert len(groups)==3 and len(rows)==4
    assert rows[0]['group_path']=='Assets / Bank & Cash Accounts'
    assert rows[0]['is_cash'] is None and rows[0]['kind']=='asset'
    assert rows[1]['kind']=='revenue'
    assert 'Duplicate ledger code in source.' in rows[1]['warnings']
    assert 'Missing ledger code.' in rows[3]['warnings']
    assert '123456' not in str(rows) and '654321' not in str(rows)

def xlsx_upload():
    book=Workbook();sheet=book.active
    for row in fixture_rows():sheet.append(row)
    content=BytesIO();book.save(content)
    return SimpleUploadedFile('chart.xlsx',content.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@pytest.mark.django_db
def test_chart_upload_requires_independent_approval_and_preserves_balances(operational_context):
    c=operational_context
    fm,finance=c['staff']('Financial Manager','chart-finance',c['a'])
    gm,manager=c['staff']('General Manager','chart-manager',c['a'])
    other,_=c['staff']('Financial Manager','chart-other',c['b'])
    root='/api/v1/financial-reports/chart-centre/'
    assert c['bartender'].get(root).status_code==403
    assert gm.post(root+'upload/',{'file':xlsx_upload()},format='multipart').status_code==403
    created=fm.post(root+'upload/',{'file':xlsx_upload()},format='multipart')
    assert created.status_code==201,created.data
    batch=created.data
    url=root+'imports/'+batch['id']+'/'
    assert other.get(url).status_code==404
    assert LedgerAccount.objects.filter(branch=c['a']).count()==0
    assert gm.post(url+'approve/',{'note':'Reviewed chart definition'},format='json').status_code==400
    assert fm.post(url+'submit/',{'rows':batch['rows'],'confirmed':True},format='json').status_code==400
    rows=batch['rows']
    rows[0].update(is_cash=True,reason='Verified cash equivalent bank')
    rows[2].update(code='30002',reason='Approved distinct bar sales code')
    rows[3].update(code='30003',reason='Approved missing ledger code')
    result=fm.post(url+'submit/',{'rows':rows,'confirmed':True},format='json')
    assert result.status_code==200,result.data
    assert fm.post(url+'approve/',{'note':'Reviewed chart definition'},format='json').status_code==403
    assert LedgerJournal.objects.count()==0
    result=gm.post(url+'approve/',{'note':'Verified approved account definitions'},format='json')
    assert result.status_code==200,result.data
    assert result.data['result']['created']==4 and result.data['result']['balances_imported']==0
    assert LedgerAccountGroup.objects.filter(branch=c['a']).count()==3
    assert LedgerAccount.objects.get(branch=c['a'],code='12001').group.path=='Assets / Bank & Cash Accounts'
    assert LedgerJournal.objects.count()==0
    assert gm.post(url+'approve/',{'note':'Repeat approval prohibited'},format='json').status_code==400
    assert fm.get(root+'export/').content.startswith(b'PK')

@pytest.mark.django_db
def test_conflicting_existing_ledger_blocks_submission(operational_context):
    c=operational_context
    fm,_=c['staff']('Financial Manager','chart-conflict-finance',c['a'])
    existing=LedgerAccount.objects.create(branch=c['a'],code='30001',name='Existing account',kind='revenue',report_group='Existing')
    root='/api/v1/financial-reports/chart-centre/'
    batch=fm.post(root+'upload/',{'file':xlsx_upload()},format='multipart').data
    rows=batch['rows'];rows[0].update(is_cash=True,reason='Verified bank cash equivalent')
    rows[2].update(code='30002',reason='Approved unique code')
    rows[3].update(include=False,reason='Missing code withheld for review')
    r=fm.post(root+'imports/'+batch['id']+'/submit/',{'rows':rows,'confirmed':True},format='json')
    assert r.status_code==400
    existing.refresh_from_db()
    assert existing.name=='Existing account' and existing.group_id is None
    assert ChartImport.objects.get(pk=batch['id']).status=='draft'
