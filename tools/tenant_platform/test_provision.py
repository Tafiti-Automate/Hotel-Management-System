import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch,MagicMock
from registry import connect,register
from provision import prepare,read_bundle,row_for,provision,NETWORK

IMAGE='axis-backend:'+'a'*40
class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.db=connect(self.root/'registry.sqlite3');self.addCleanup(self.db.close)
        self.a=register(self.db,'hotel-a','Hotel A','hotel-a.example.test','hotel','db-a','operator')
        self.b=register(self.db,'retail-b','Retail B','retail-b.example.test','supermarket','db-b','operator')
    def test_isolated_private_bundles(self):
        a=row_for(self.db,'hotel-a');b=row_for(self.db,'retail-b')
        p=prepare(self.db,a,self.root,IMAGE,'operator');q=prepare(self.db,b,self.root,IMAGE,'operator')
        ca=json.loads((p/'compose.json').read_text());cb=json.loads((q/'compose.json').read_text())
        self.assertNotEqual(ca['name'],cb['name'])
        self.assertNotEqual(ca['services']['db']['environment']['POSTGRES_PASSWORD'],cb['services']['db']['environment']['POSTGRES_PASSWORD'])
        self.assertEqual(cb['services']['backend']['environment']['AXIS_DEPLOYMENT_PROFILE'],'retail_preview')
        self.assertEqual(cb['services']['backend']['environment']['AXIS_RETAIL_CASH_PILOT'],'0')
        self.assertTrue(ca['networks']['database']['internal'])
        self.assertFalse(any('ports' in s for s in ca['services'].values()))
        self.assertEqual(read_bundle(self.db,a,self.root)[0],p)
        with self.assertRaises(ValueError):prepare(self.db,a,self.root,IMAGE,'operator')
        ca['services']['backend']['environment']['DATABASE_URL']='postgresql://other.example/other'
        (p/'compose.json').write_text(json.dumps(ca))
        with self.assertRaises(ValueError):read_bundle(self.db,a,self.root)
    def test_start_verifies_without_activation(self):
        row=row_for(self.db,'retail-b');prepare(self.db,row,self.root,IMAGE,'operator')
        with patch('provision.docker') as docker:
            docker.return_value=MagicMock(stdout=json.dumps([{'Name':NETWORK,'Driver':'bridge','Internal':True}]))
            provision(self.db,row,self.root,'operator','tenant-admin','unique-temporary-password')
            calls=docker.call_args_list
            self.assertTrue(any('bootstrap_tenant' in c.args[0] and 'unique-temporary-password' in c.kwargs['input'] for c in calls))
            self.assertTrue(any('check_tenant_installation' in c.args[0] for c in calls))
        self.assertEqual(self.db.execute('SELECT status FROM provisioning WHERE tenant_id=?',(self.b,)).fetchone()[0],'verified')
        self.assertEqual(row_for(self.db,'retail-b')['state'],'pending')
        with self.assertRaises(ValueError):provision(self.db,row,self.root,'operator','tenant-admin','another-temporary-password')
    def test_failure_does_not_activate_or_mark_verified(self):
        row=row_for(self.db,'hotel-a');prepare(self.db,row,self.root,IMAGE,'operator')
        with patch('provision.docker',side_effect=OSError('simulated failure')):
            with self.assertRaises(OSError):provision(self.db,row,self.root,'operator','tenant-admin','unique-temporary-password')
        self.assertEqual(self.db.execute('SELECT status FROM provisioning WHERE tenant_id=?',(self.a,)).fetchone()[0],'prepared')
