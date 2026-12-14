from decimal import Decimal
from io import BytesIO
import pytest
from django.utils import timezone
from openpyxl import load_workbook
from apps.finance.pos_report_centre import CATALOG, aggregate_sales, export_report
from apps.hospitality.models import POSMembership
from .test_hospitality_api import operational_context

def test_aggregate_uses_decimal_and_preserves_cost():
    rows=[dict(gross=Decimal('10.01'),tax=Decimal('1.01'),net=Decimal('9'),cogs=Decimal('4'))]*2
    result=aggregate_sales(rows,lambda r:'A')[0]
    assert result['gross']==Decimal('20.02') and result['cogs']==Decimal('8') and result['bills']==2

def test_excel_exports_numeric_values_and_literal_untrusted_text():
    meta=CATALOG['cash']
    result=export_report(meta,[{'check':'=1+1','gross':'12.34'},{'check':'two','gross':'5.01'}],'Test','xlsx')
    ws=load_workbook(BytesIO(result.content)).active
    assert ws['C5'].data_type=='s' and ws['C5'].value=='=1+1'
    assert ws['I5'].value==12.34 and ws['I6'].value==5.01
    assert export_report(meta,[],'Test','pdf').content.startswith(b'%PDF')

@pytest.mark.django_db
def test_catalogue_scope_and_unimplemented_reports(operational_context):
    c=operational_context
    fm,_=c['staff']('Financial Manager','pos-centre-fm',c['a'])
    root='/api/v1/financial-reports/pos-report-centre/'
    day=timezone.localdate().isoformat()
    params={'start':day,'end':day}
    assert fm.get(root).status_code==200
    assert c['bartender'].get(root).status_code==403
    assert fm.get(root,{'branch':str(c['b'].pk)}).status_code==403
    assert fm.get(root+'cash/',dict(params,outlet=str(c['outlet_b'].pk))).status_code==403
    assert fm.get(root+'cash/',params).data['rows']==[]
    assert fm.get(root+'member-payments/',params).status_code==200
    assert fm.get(root+'item-returns/',params).status_code==200
    assert fm.get(root+'item-returns/',params).data['rows']==[]
    assert fm.get(root+'cash/',dict(params,output_format='xlsx')).content.startswith(b'PK')
