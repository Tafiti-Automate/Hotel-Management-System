"""Unit-test the production database guard without needing a running database."""
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'hotel_erp_backend'))
from core.retail_cloud_config import validate_cloud_database

TENANT='12345678-1234-1234-1234-123456789abc'
NAME='axis_'+TENANT.replace('-','')

class CloudConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        ca=Path(self.tmp.name)/'ca.pem'
        ca.write_text('test fixture, not a production certificate')
        self.env=dict(AXIS_DEPLOYMENT_PROFILE='retail_preview',AXIS_RETAIL_ISOLATED_INSTALLATION='1',
                      DJANGO_SECRET_KEY='x'*64,AUDIT_LOG_HMAC_KEY='y'*64,
                      AXIS_CLOUD_DB_HOST='retail-db.internal',DATABASE_URL=f'postgresql://{NAME}:secret@retail-db.internal:5432/{NAME}',
                      AXIS_DB_SSLROOTCERT=str(ca))
    def test_dedicated_database_contract(self):
        self.assertEqual(validate_cloud_database(self.env,TENANT),(NAME,self.env['AXIS_DB_SSLROOTCERT']))
    def test_rejects_wrong_database_role_profile_or_tls(self):
        for patch in (
            {'DATABASE_URL':'postgresql://hotel:secret@retail-db.internal/hotel'},
            {'DATABASE_URL':f'postgresql://hotel:secret@retail-db.internal/{NAME}'},
            {'DATABASE_URL':f'postgresql://{NAME}:secret@other.internal/{NAME}'},
            {'DATABASE_URL':self.env['DATABASE_URL']+'?sslmode=disable'},
            {'AXIS_DB_SSLROOTCERT':'missing.pem'}, {'AXIS_RETAIL_FICTIONAL_DEMO':'1'},
            {'AXIS_DEPLOYMENT_PROFILE':'hospitality'}, {'AXIS_RETAIL_ISOLATED_INSTALLATION':'0'},
            {'AUDIT_LOG_HMAC_KEY':self.env['DJANGO_SECRET_KEY']},{'REDIS_URL':'redis://shared'},{'POS_MOMO_ENABLED':'true'},
        ):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                validate_cloud_database(dict(self.env,**patch),TENANT)
    def test_no_configuration_fallback(self):
        with self.assertRaises(ValueError):validate_cloud_database({},TENANT)
        with self.assertRaises(ValueError):validate_cloud_database(self.env,'')

    def test_combined_still_requires_same_dedicated_database(self):
        self.assertEqual(validate_cloud_database(dict(self.env,AXIS_DEPLOYMENT_PROFILE='combined'),TENANT),(NAME,self.env['AXIS_DB_SSLROOTCERT']))
        with self.assertRaises(ValueError):
            validate_cloud_database(dict(self.env,AXIS_DEPLOYMENT_PROFILE='combined',DATABASE_URL='postgresql://hotel:secret@retail-db.internal/hotel'),TENANT)
