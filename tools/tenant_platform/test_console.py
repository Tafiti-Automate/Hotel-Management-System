import io
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults
from console import Console,init_operator
from registry import connect,change_state
from contextlib import closing

class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        init_operator(self.root/'operator.json','provider-admin','a unique test password 123')
        self.app=Console(self.root/'registry.sqlite3',self.root/'operator.json',self.root/'releases')
        self.cookie=''

    def call(self,path='/',method='GET',form=None,origin=None,host=None,query=''):
        env={};setup_testing_defaults(env)
        payload=urlencode(form or {}).encode()
        env.update(PATH_INFO=path,QUERY_STRING=query,REQUEST_METHOD=method,HTTP_HOST=host or self.app.host,HTTP_COOKIE=self.cookie,CONTENT_LENGTH=str(len(payload)),CONTENT_TYPE='application/x-www-form-urlencoded')
        env['wsgi.input']=io.BytesIO(payload)
        if method=='POST':env['HTTP_ORIGIN']=self.app.origin if origin is None else origin
        response=[]
        body=b''.join(self.app(env,lambda status,headers:response.extend([status,dict(headers)]))).decode()
        status,headers=response
        if 'Set-Cookie' in headers:self.cookie=headers['Set-Cookie'].split(';')[0]
        return int(status.split()[0]),headers,body

    def login(self):
        self.assertEqual(self.call('/login','POST',{'username':'provider-admin','password':'a unique test password 123'})[0],303)
        self.assertTrue(self.cookie)
        return next(iter(self.app.sessions.values()))['csrf']

    def register(self,csrf):
        return self.call('/register','POST',dict(csrf=csrf,name='Retail <script>',slug='shop-a',host='shop-a.example.test',industry='supermarket',database_ref='pg-shop-a'))

    def test_registration_lifecycle_release_and_logout(self):
        self.assertEqual(self.call('/')[0],303)
        self.assertEqual(self.call('/register','POST',{})[0],401)
        csrf=self.login()
        self.assertEqual(self.register('wrong')[0],403)
        self.assertEqual(self.register(csrf)[0],303)
        self.assertEqual(self.register(csrf)[0],409)
        status,_,body=self.call('/business/shop-a')
        self.assertEqual(status,200)
        self.assertIn('Retail &lt;script&gt;',body)
        self.assertNotIn('Retail <script>',body)
        self.assertIn('AXIS_RETAIL_CASH_PILOT',body)
        stamp=re.search('name="updated_at" value="([^"]+)"',body).group(1)
        data=dict(csrf=csrf,state='active',updated_at=stamp,evidence='Verified synthetic isolation and acceptance',confirm='yes')
        self.assertEqual(self.call('/business/shop-a/state','POST',data)[0],303)
        self.assertEqual(self.call('/business/shop-a/state','POST',data)[0],400)
        self.assertEqual(self.call('/release','POST',dict(csrf=csrf,confirm='yes'))[0],303)
        bundles=list((self.root/'releases').iterdir())
        self.assertEqual(len(bundles),1)
        self.assertIn('shop-a.example.test',(bundles[0]/'Caddyfile').read_text())
        self.assertIn('provider-admin',self.call('/audit')[2])
        self.assertEqual(self.call('/logout','POST',{'csrf':csrf})[0],303)
        self.assertEqual(self.call('/')[0],303)

    def test_origin_host_csrf_and_expiry(self):
        self.assertEqual(self.call('/',host='evil.example.test')[0],403)
        self.assertEqual(self.call('/login','POST',{'username':'provider-admin','password':'a unique test password 123'},origin='http://evil.example.test')[0],403)
        csrf=self.login()
        self.assertEqual(self.call('/register','POST',{'csrf':csrf},origin='')[0],403)
        session=next(iter(self.app.sessions.values()))
        session['last']-=901
        self.assertEqual(self.call('/')[0],303)

    def test_rate_limit_and_secret_file(self):
        for _ in range(5):self.assertEqual(self.call('/login','POST',{'username':'bad','password':'bad'})[0],401)
        self.assertEqual(self.call('/login','POST',{'username':'provider-admin','password':'a unique test password 123'})[0],429)
        self.assertNotIn('a unique test password 123',(self.root/'operator.json').read_text())
        with self.assertRaises(FileExistsError):init_operator(self.root/'operator.json','new-admin','another unique password')

    def test_direct_industry_registration_and_filter(self):
        csrf=self.login()
        retail=dict(csrf=csrf,name='Shop A',slug='shop-a',host='shop-a.example.test',industry='supermarket',database_ref='pg-shop-a')
        hotel=dict(csrf=csrf,name='Hotel B',slug='hotel-b',host='hotel-b.example.test',industry='hotel',database_ref='pg-hotel-b')
        self.assertEqual(self.call('/register','POST',dict(retail,preset='hotel_full'))[0],400)
        self.assertEqual(self.call('/register','POST',dict(retail,preset='retail_checkout'))[0],303)
        self.assertEqual(self.call('/register','POST',hotel)[0],303)
        self.assertIn('Full hospitality suite',self.call('/business/hotel-b')[2])
        detail=self.call('/business/shop-a')[2]
        self.assertIn('Retail checkout and returns',detail)
        self.assertIn('AXIS_MODULE_PRESET',detail)
        self.assertIn('Save initial configuration',detail)
        overview=self.call('/',query='industry=supermarket')[2]
        self.assertIn('Shop A',overview)
        self.assertNotIn('Hotel B',overview)
        self.assertNotIn('/billing',overview)
        for path in ('/billing','/billing/plan','/business/shop-a/subscription','/business/shop-a/payment'):
            with self.subTest(path=path):
                self.assertEqual(self.call(path)[0],404)
                self.assertEqual(self.call(path,'POST',{'csrf':csrf})[0],404)
        self.assertNotIn('subscription',detail.lower())
        with closing(connect(self.app.registry)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tenant").fetchone()[0],2)
            self.assertFalse(db.execute("SELECT name FROM sqlite_master WHERE name='subscription_term'").fetchone())

    def test_product_brand_registration(self):
        csrf=self.login()
        status,_,body=self.call('/new')
        self.assertEqual(status,200)
        self.assertIn('I3 Solutions',body)
        self.assertIn('name="brand"',body)
        result=self.call('/register','POST',dict(csrf=csrf,name='I3 Client',slug='i3-client',host='i3-client.example.test',industry='combined',database_ref='pg-i3-client',brand='i3'))
        self.assertEqual(result[0],303)
        self.assertIn('I3 Solutions',self.call('/business/i3-client')[2])
        with closing(connect(self.root/'registry.sqlite3')) as db:
            self.assertEqual(db.execute("SELECT product_brand FROM tenant WHERE slug='i3-client'").fetchone()[0],'i3')
