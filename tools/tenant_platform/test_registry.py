import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from registry import connect,register,change_state,render,tenant_env

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.db=connect(self.root/'registry.sqlite3')
        self.addCleanup(self.db.close)

    def add(self,slug,host,industry,ref):
        return register(self.db,slug,slug,host,industry,ref,'operator')

    def test_independent_routes_and_pending_exclusion(self):
        a=self.add('hotel-a','hotel-a.example.test','hotel','pg-hotel-a')
        b=self.add('retail-b','retail-b.example.test','supermarket','pg-retail-b')
        self.add('pending-c','pending-c.example.test','retail_shop','pg-retail-c')
        for slug in ('hotel-a','retail-b'):change_state(self.db,slug,'active','operator','Disposable database and access test verified')
        render(self.db,self.root/'release')
        data=json.loads((self.root/'release/frontend-routes.json').read_text())
        self.assertEqual(data['hotel-a.example.test'],{'tenantId':a,'backend':'http://axis-tenant-hotel-a:8000','profile':'hospitality'})
        self.assertEqual(data['retail-b.example.test']['tenantId'],b)
        directory=json.loads((self.root/'release/business-directory.json').read_text())
        self.assertEqual(directory,{'hotel-a':'hotel-a.example.test','retail-b':'retail-b.example.test'})
        self.assertNotIn('pending-c.example.test',data)
        self.assertNotIn('pending-c.example.test',(self.root/'release/Caddyfile').read_text())
        self.assertEqual(json.loads((self.root/'release/retail-b.env.json').read_text())['AXIS_RETAIL_CASH_PILOT'],'0')
        change_state(self.db,'retail-b','suspended','operator','Controlled workspace suspension verified')
        render(self.db,self.root/'second')
        self.assertNotIn('retail-b.example.test',json.loads((self.root/'second/frontend-routes.json').read_text()))
        self.assertNotIn('retail-b',json.loads((self.root/'second/business-directory.json').read_text()))
        with self.assertRaises(ValueError):render(self.db,self.root/'second')

    def test_duplicates_and_invalid_values(self):
        self.add('a','a.example.test','hotel','pg-first')
        for args in [('b','a.example.test','supermarket','pg-second'),('b','b.example.test','supermarket','pg-first')]:
            with self.assertRaises(sqlite3.IntegrityError):self.add(*args)
        for args in [('a;bad','b.example.test','hotel','pg-second'),('b','bad.example.test\n','hotel','pg-second'),('b','b.example.test','hotel','postgresql://secret')]:
            with self.assertRaises(ValueError):self.add(*args)
        with self.assertRaises(ValueError):render(self.db,self.root/'none')

    def test_branded_tenant_does_not_rename_other_businesses(self):
        self.add('hotel-a','hotel-a.example.test','hotel','pg-hotel-a')
        register(self.db,'i3-client','Client business','i3.example.test','combined','pg-i3','operator',brand='i3')
        for slug in ('hotel-a','i3-client'):
            change_state(self.db,slug,'active','operator','Validated independent synthetic workspaces')
        render(self.db,self.root/'brand-release')
        routes=json.loads((self.root/'brand-release/frontend-routes.json').read_text())
        self.assertNotIn('brand',routes['hotel-a.example.test'])
        self.assertEqual(routes['i3.example.test']['brand'],'i3')
        self.assertEqual(routes['i3.example.test']['profile'],'combined')
        self.assertEqual(json.loads((self.root/'brand-release/i3-client.env.json').read_text())['AXIS_PRODUCT_BRAND'],'i3')
        self.assertNotIn('AXIS_PRODUCT_BRAND',json.loads((self.root/'brand-release/hotel-a.env.json').read_text()))
        with self.assertRaises(ValueError):
            register(self.db,'evil','Invalid','evil.example.test','hotel','pg-evil','operator',brand='<script>')
