"""Regression coverage for direct business administration and legacy record retention."""
import json
import tempfile
import unittest
from pathlib import Path
from registry import connect, register, configure_modules, selected_preset, change_state, render, tenant_env

# The exact retired provider schema, retained as a migration test fixture only.
LEGACY_SCHEMA = """
    CREATE TABLE IF NOT EXISTS billing_plan(
        code TEXT PRIMARY KEY, tier TEXT NOT NULL, preset TEXT NOT NULL,
        monthly INTEGER NOT NULL CHECK(monthly>0), annual INTEGER NOT NULL CHECK(annual>0),
        branch_limit INTEGER NOT NULL CHECK(branch_limit>0), user_limit INTEGER NOT NULL CHECK(user_limit>0),
        created_by TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS subscription_term(
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenant(id), plan_code TEXT NOT NULL REFERENCES billing_plan(code),
        cycle TEXT NOT NULL CHECK(cycle IN ('monthly','annual','trial')),
        starts TEXT NOT NULL, ends TEXT NOT NULL CHECK(ends>starts),
        grace_days INTEGER NOT NULL CHECK(grace_days BETWEEN 0 AND 30),
        charge INTEGER NOT NULL CHECK(charge>=0), evidence TEXT NOT NULL,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(tenant_id,starts));
    CREATE TABLE IF NOT EXISTS subscription_invoice(
        id TEXT PRIMARY KEY, term_id TEXT NOT NULL UNIQUE REFERENCES subscription_term(id),
        amount INTEGER NOT NULL CHECK(amount>0), due TEXT NOT NULL,
        issued_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS subscription_payment(
        id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL REFERENCES subscription_invoice(id),
        amount INTEGER NOT NULL CHECK(amount>0), reference TEXT NOT NULL UNIQUE,
        received TEXT NOT NULL, evidence TEXT NOT NULL, recorded_by TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS term_tenant_idx ON subscription_term(tenant_id,starts,ends);
    CREATE INDEX IF NOT EXISTS payment_invoice_idx ON subscription_payment(invoice_id);
    CREATE TABLE IF NOT EXISTS billing_event(
        id INTEGER PRIMARY KEY, action TEXT NOT NULL, record_id TEXT NOT NULL,
        operator TEXT NOT NULL, evidence TEXT NOT NULL, happened_at TEXT NOT NULL);
    """
LEGACY_TABLES = ('billing_plan', 'subscription_term', 'subscription_invoice', 'subscription_payment', 'billing_event')

class SubscriptionRetirementTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.path=self.root/'registry.sqlite3'
        self.db=connect(self.path)
        self.addCleanup(lambda: self.db.close())

    def row(self,slug):
        return self.db.execute('SELECT * FROM tenant WHERE slug=?',(slug,)).fetchone()

    def test_new_workspaces_need_no_commercial_records(self):
        for slug,industry,expected in (('hotel','hotel','hotel_full'),('market','supermarket','retail_full'),('shop','retail_shop','retail_full')):
            register(self.db,slug,slug,slug+'.example.test',industry,'pg-'+slug,'operator')
            self.assertEqual(selected_preset(self.row(slug)),expected)
            change_state(self.db,slug,'active','operator','Synthetic verified isolation and readiness')
        tables={r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(tables.isdisjoint(LEGACY_TABLES))
        render(self.db,self.root/'release')
        self.assertEqual(set(json.loads((self.root/'release/business-directory.json').read_text())),{'hotel','market','shop'})
        self.assertEqual(tenant_env(self.row('market'))['AXIS_RETAIL_CASH_PILOT'],'0')

    def test_legacy_subscription_history_is_preserved_but_not_an_access_gate(self):
        key=register(self.db,'market','Market','market.example.test','supermarket','pg-market','operator')
        self.db.executescript(LEGACY_SCHEMA)
        with self.db:
            self.db.execute('INSERT INTO billing_plan VALUES (?,?,?,?,?,?,?,?,?)',
                ('old-plan','Professional','retail_full',100000,1000000,2,10,'operator','2020-01-01'))
            self.db.execute('INSERT INTO subscription_term VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                ('old-term',key,'old-plan','monthly','2020-01-01','2020-02-01',0,100000,'Historical contract','operator','2020-01-01'))
            self.db.execute('INSERT INTO subscription_invoice VALUES (?,?,?,?,?)',
                ('old-invoice','old-term',100000,'2020-01-01','2020-01-01'))
            self.db.execute('INSERT INTO subscription_payment VALUES (?,?,?,?,?,?,?,?)',
                ('old-payment','old-invoice',50000,'BANK-001','2020-01-01','Historical receipt','operator','2020-01-01'))
            self.db.execute('INSERT INTO billing_event VALUES (?,?,?,?,?,?)',
                (1,'payment_recorded','old-payment','operator','Historical receipt','2020-01-01'))
        def snapshot():
            return {table:[tuple(r) for r in self.db.execute('SELECT * FROM '+table)] for table in LEGACY_TABLES}
        history=snapshot()
        self.db.close()
        self.db=connect(self.path)
        configure_modules(self.db,'market','retail_catalogue','operator',self.row('market')['updated_at'])
        self.assertEqual(selected_preset(self.row('market')),'retail_catalogue')
        change_state(self.db,'market','active','operator','Synthetic verified isolation and readiness')
        render(self.db,self.root/'release')
        self.assertEqual(json.loads((self.root/'release/business-directory.json').read_text()),{'market':'market.example.test'})
        self.assertEqual(snapshot(),history)
        self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(),[])
        with self.assertRaises(ValueError):
            configure_modules(self.db,'market','retail_full','operator',self.row('market')['updated_at'])
