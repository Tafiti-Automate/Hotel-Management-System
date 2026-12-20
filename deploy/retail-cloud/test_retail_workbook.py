import base64,csv,io,sys,unittest
from datetime import date
from pathlib import Path
from openpyxl import Workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'hotel_erp_backend'))
from apps.inventory.retail_workbook import HEADERS,workbook_to_csv

class WorkbookTests(unittest.TestCase):
    def workbook(self,patch=None,more_sheet=False):
        w=Workbook();s=w.active
        s.append(HEADERS)
        row=['000SKU','Milk','0001','piece','piece','000123;000456',False,True,True,1000,None,None,'standard',18,date(2026,12,21),'Test evidence']
        for index,value in (patch or {}).items():row[index]=value
        s.append(row)
        if more_sheet:w.create_sheet('other')
        b=io.BytesIO();w.save(b);w.close()
        return base64.b64encode(b.getvalue()).decode()
    def test_preserves_text_barcodes_dates_and_boolean(self):
        data=list(csv.DictReader(io.StringIO(workbook_to_csv(self.workbook()))))[0]
        self.assertEqual(data['sku'],'000SKU')
        self.assertEqual(data['category_code'],'0001')
        self.assertEqual(data['barcodes'],'000123;000456')
        self.assertEqual(data['effective_date'],'2026-12-21')
        self.assertEqual(data['weighted'],'false')
        self.assertEqual(data['expiry_tracking'],'true')
    def test_rejects_numeric_identifier_and_formula(self):
        for patch in ({5:123},{0:123},{1:'=1+1'},{9:'=SUM(1,2)'}):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                workbook_to_csv(self.workbook(patch))
    def test_rejects_multiple_sheets_and_invalid_encoding(self):
        for value in (self.workbook(more_sheet=True),'bad!',''):
            with self.assertRaises(ValueError):workbook_to_csv(value)
