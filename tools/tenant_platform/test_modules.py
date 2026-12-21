import unittest
import tempfile
from pathlib import Path
from registry import connect,register,configure_modules,selected_preset,tenant_env,change_state
from provision import prepare

class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.db=connect(self.root/'registry.sqlite3');self.addCleanup(self.db.close)
        register(self.db,'retail','Retail','retail.example.test','supermarket','retail-db','operator')
    def row(self):
        return self.db.execute("SELECT * FROM tenant WHERE slug='retail'").fetchone()
    def test_defaults_and_config_lock(self):
        row=self.row()
        assert selected_preset(row)=='retail_full'
        assert 'AXIS_MODULE_PRESET' not in tenant_env(row)
        with self.assertRaises(ValueError):configure_modules(self.db,'retail','hotel_full','operator',row['updated_at'])
        configure_modules(self.db,'retail','retail_catalogue','operator',row['updated_at'])
        updated=self.row()
        self.assertEqual(tenant_env(updated)['AXIS_MODULE_PRESET'],'retail_catalogue')
        with self.assertRaises(ValueError):configure_modules(self.db,'retail','retail_checkout','operator',row['updated_at'])
        dest=prepare(self.db,updated,self.root,'axis-backend:'+'a'*40,'operator')
        import json
        self.assertEqual(json.loads((dest/'compose.json').read_text())['services']['backend']['environment']['AXIS_MODULE_PRESET'],'retail_catalogue')
        with self.assertRaises(ValueError):configure_modules(self.db,'retail','retail_checkout','operator',updated['updated_at'])
    def test_active_workspace_cannot_change_initial_preset(self):
        change_state(self.db,'retail','active','operator','Synthetic readiness evidence confirmed')
        with self.assertRaises(ValueError):configure_modules(self.db,'retail','shared_only','operator',self.row()['updated_at'])

    def test_combined_registry_starts_with_safe_unclassified_branches(self):
        register(self.db,'combined','Combined Business','combined.example.test','combined','combined-db','operator')
        row=self.db.execute("SELECT * FROM tenant WHERE slug='combined'").fetchone()
        self.assertEqual(selected_preset(row),'combined_full')
        env=tenant_env(row)
        self.assertEqual(env['AXIS_DEPLOYMENT_PROFILE'],'combined')
        self.assertEqual(env['AXIS_RETAIL_ISOLATED_INSTALLATION'],'1')
        self.assertEqual(env['AXIS_COMBINED_BRANCH_SECTORS'],'{}')
        self.assertEqual(env['AXIS_RETAIL_CASH_PILOT'],'0')
        dest=prepare(self.db,row,self.root,'axis-backend:'+'a'*40,'operator')
        import json
        self.assertEqual(json.loads((dest/'compose.json').read_text())['services']['backend']['environment']['AXIS_DEPLOYMENT_PROFILE'],'combined')
