import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from registry import connect,register,change_state,configure_modules
from hotel_clone import compare,write_private,sha_file,environment
from hotel_adoption import record_shadow,review

class HotelAdoptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.db=connect(self.root/'registry.sqlite3');self.addCleanup(self.db.close)
        self.tenant=register(self.db,'hotel','Hotel','hotel.example.test','hotel','private-db','operator')
        self.archive=self.root/'hotel.pgcustom';write_private(self.archive,'fictional archive test')
        self.manifest=self.root/'reconciliation.json'
        self.tables={k:{'rows':1,'sha256':'a'*64} for k in ('django_migrations','organization_hotel','accounts_user','departments_branch')}
        write_private(self.manifest,json.dumps(dict(version=1,kind='hotel_shadow_copy',tenant_id=self.tenant,source_database='legacy',target_database='axis_'+self.tenant.replace('-',''),archive_sha256=sha_file(self.archive),tables=self.tables,verified_at='2026-12-15T00:00:00+00:00')))
    def test_shadow_gate_and_review(self):
        digest=record_shadow(self.db,'hotel',self.manifest,self.archive,'operator')
        from provision import prepare
        row=self.db.execute('SELECT * FROM tenant WHERE id=?',(self.tenant,)).fetchone()
        with self.assertRaises(ValueError):prepare(self.db,row,self.root,'axis-backend:'+'a'*40,'operator')
        with self.assertRaises(ValueError):change_state(self.db,'hotel','active','operator','Synthetic reviewed activation evidence')
        with self.assertRaises(ValueError):review(self.db,'hotel',digest,'operator','Synthetic evidence of all acceptance and backup checks completed',[])
        row=self.db.execute('SELECT * FROM tenant WHERE id=?',(self.tenant,)).fetchone()
        with self.assertRaises(ValueError):configure_modules(self.db,'hotel','shared_only','operator',row['updated_at'])
        review(self.db,'hotel',digest,'operator','Synthetic evidence of all acceptance and backup checks completed',['write_freeze','final_reconciliation','audit_chain','media','auth','financial_acceptance','rollback'])
        change_state(self.db,'hotel','active','operator','Synthetic reviewed activation evidence')
    def test_archive_and_row_digest_mismatch(self):
        compare(self.tables,self.tables.copy())
        changed=dict(self.tables);changed['accounts_user']={'rows':1,'sha256':'b'*64}
        with self.assertRaises(ValueError):compare(self.tables,changed)
        self.archive.write_text('tampered')
        with self.assertRaises(ValueError):record_shadow(self.db,'hotel',self.manifest,self.archive,'operator')
    def test_private_libpq_files(self):
        p=self.root/'service';q=self.root/'pass';write_private(p,'test');write_private(q,'test')
        env=environment(p,q,'source')
        self.assertEqual(env['PGSERVICE'],'source')
        p.chmod(0o644)
        with self.assertRaises(ValueError):environment(p,q,'source')
