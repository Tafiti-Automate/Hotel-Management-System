import unittest
import tempfile
from pathlib import Path
from datetime import date
from registry import connect,register,configure_modules
from billing import create_plan,create_term,record_payment,invoice_rows,terms,status,metrics

class BillingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=connect(Path(self.tmp.name)/'registry.sqlite3');self.addCleanup(self.db.close)
        self.tenant=register(self.db,'retail','Retail','retail.example.test','supermarket','retail-db','operator')
        create_plan(self.db,'enterprise-v1','Enterprise','retail_full','100000','1000000','4','25','operator')
        self.d=date(2026,12,31)

    def term(self,cycle,start,grace='7',code='enterprise-v1'):
        return create_term(self.db,'retail',code,cycle,start,'14',grace,'Agreed synthetic contract','operator',as_of=self.d)

    def test_trial_renewal_invoice_and_exact_partial_payments(self):
        self.term('trial','2026-12-31')
        self.assertEqual(status(terms(self.db,self.tenant),self.d)[0],'Trial')
        self.assertEqual(len(invoice_rows(self.db)),0)
        with self.assertRaises(ValueError):self.term('trial','2027-01-14')
        with self.assertRaises(ValueError):self.term('monthly','2027-01-01')
        self.term('monthly','2027-01-14')
        inv=invoice_rows(self.db)[0];key=inv['id']
        self.assertEqual(inv['amount'],100000)
        self.assertEqual(status(terms(self.db,self.tenant),date(2027,1,14))[0],'Payment grace')
        p=record_payment(self.db,key,'40000','bank-001','2027-01-14','Verified synthetic bank evidence','operator',date(2027,1,14))
        self.assertEqual(record_payment(self.db,key,'40000','BANK-001','2027-01-14','Verified synthetic bank evidence','operator',date(2027,1,14)),p)
        with self.assertRaises(ValueError):record_payment(self.db,key,'40001','BANK-001','2027-01-14','Verified synthetic bank evidence','operator',date(2027,1,14))
        with self.assertRaises(ValueError):record_payment(self.db,key,'60001','bank-002','2027-01-14','Verified synthetic bank evidence','operator',date(2027,1,14))
        self.assertEqual(status(terms(self.db,self.tenant),date(2027,1,21))[0],'Overdue — review required')
        record_payment(self.db,key,'60000','bank-002','2027-01-21','Verified synthetic bank evidence','operator',date(2027,1,21))
        self.assertEqual(status(terms(self.db,self.tenant),date(2027,1,21))[0],'Paid')
        self.assertEqual(metrics(self.db,date(2027,1,21))['received_month'],100000)
        self.assertEqual(metrics(self.db,date(2027,1,21))['outstanding'],0)
        self.assertEqual(metrics(self.db,date(2027,1,21))['contracted_mrr'],100000)
        self.assertEqual(status(terms(self.db,self.tenant),date(2027,2,14))[0],'Renewal grace')
        self.assertEqual(status(terms(self.db,self.tenant),date(2027,2,21))[0],'Expired — review required')
        self.assertEqual(self.db.execute('SELECT state FROM tenant WHERE id=?',(self.tenant,)).fetchone()[0],'pending')

    def test_month_end_and_incompatible_plan(self):
        self.term('monthly','2026-12-31')
        self.assertEqual(terms(self.db,self.tenant)[0]['ends'],'2027-01-31')
        self.term('monthly','2027-01-31')
        self.assertEqual(terms(self.db,self.tenant)[0]['ends'],'2027-02-28')
        create_plan(self.db,'hotel-v1','Professional','hotel_full','200000','2000000','3','10','operator')
        with self.assertRaises(ValueError):self.term('annual','2027-02-28',code='hotel-v1')
        with self.assertRaises(ValueError):create_plan(self.db,'invalid','Starter','shared_only','0','20','1','1','operator')
        self.assertEqual(len(invoice_rows(self.db)),2)

    def test_annual_price_and_version_snapshot(self):
        self.term('annual','2026-12-31')
        create_plan(self.db,'enterprise-v2','Enterprise','retail_full','200000','2000000','6','40','operator')
        self.assertEqual(invoice_rows(self.db)[0]['amount'],1000000)
        self.assertEqual(metrics(self.db,self.d)['contracted_mrr'],83333)

    def test_subscription_locks_contract_package(self):
        self.term('monthly','2026-12-31')
        row=self.db.execute('SELECT * FROM tenant WHERE id=?',(self.tenant,)).fetchone()
        with self.assertRaises(ValueError):
            configure_modules(self.db,'retail','retail_catalogue','operator',row['updated_at'])
        self.assertEqual(self.db.execute('SELECT module_preset FROM tenant WHERE id=?',(self.tenant,)).fetchone()[0],'')
