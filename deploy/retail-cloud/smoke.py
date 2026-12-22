"""Disposable managed-TLS PostgreSQL + private retail worker + public gateway smoke."""
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
import uuid

HOST='retail-cloud.example.test'
PORT=18444
SLUG='cloud-test'
REUSE_EXISTING=os.environ.get('AXIS_CI_REUSE_EXISTING')=='1'
PROFILE='combined' if REUSE_EXISTING else 'retail_preview'
WORKER='hotel-backend' if REUSE_EXISTING else 'axis-tenant-'+SLUG
GATEWAY_PORT=3000 if REUSE_EXISTING else 8080
DBHOST='retail-db'
PROJECT='axis-retail-cloud-ci'

def run(cmd,**kwargs):
    return subprocess.run(cmd,check=True,timeout=300,**kwargs)

def certificates(root):
    tls=root/'tls';tls.mkdir(mode=0o755)
    # Only the CA public cert is mounted into the app. The DB key is mounted
    # into the disposable PostgreSQL container, then copied privately.
    for args in [
        ['req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=AXIS disposable test CA','-keyout',str(tls/'ca.key'),'-out',str(tls/'ca.crt'),'-addext','basicConstraints=critical,CA:TRUE'],
        ['req','-newkey','rsa:2048','-nodes','-subj','/CN='+DBHOST,'-keyout',str(tls/'server.key'),'-out',str(tls/'server.csr')],
    ]:
        run(['openssl',*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    ext=tls/'server.ext';ext.write_text('subjectAltName=DNS:'+DBHOST+'\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n')
    run(['openssl','x509','-req','-in',str(tls/'server.csr'),'-CA',str(tls/'ca.crt'),'-CAkey',str(tls/'ca.key'),'-CAcreateserial','-days','1','-out',str(tls/'server.crt'),'-extfile',str(ext)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for path in (tls/'server.crt',tls/'ca.crt'):path.chmod(0o644)
    (tls/'server.key').chmod(0o600)
    return tls

def spec(root,backend,frontend,tenant):
    tls=certificates(root)
    dbname='axis_'+tenant.replace('-','')
    password=secrets.token_hex(32)
    backend_env=dict(
        AXIS_TENANT_ID=tenant,AXIS_TENANT_HOST=HOST,DJANGO_ALLOWED_HOSTS=HOST,
        # Northflank injects its own provider service host, which must never
        # replace the registered frontend hostname in routed tenant settings.
        NF_HOSTS='backend-service.example.test',
        AXIS_DEPLOYMENT_PROFILE=PROFILE,AXIS_RETAIL_ISOLATED_INSTALLATION='1',
        AXIS_CLOUD_DB_HOST=DBHOST,AXIS_DB_SSLROOTCERT='/cert/ca.crt',
        DATABASE_URL=f'postgresql://{dbname}:{password}@{DBHOST}:5432/{dbname}',
        DJANGO_SECRET_KEY=secrets.token_hex(48),AUDIT_LOG_HMAC_KEY=secrets.token_hex(48),
        AXIS_RETAIL_FISCAL_POLICY='internal_test',AXIS_RETAIL_CASH_PILOT='0',
    )
    gateway_env=dict(AXIS_TENANT_ID=tenant,AXIS_TENANT_HOST=HOST,AXIS_BUSINESS_SLUG=SLUG,AXIS_DEPLOYMENT_PROFILE=PROFILE)
    if REUSE_EXISTING:
        gateway_env.update(AXIS_REUSE_EXISTING_SERVICES='1',AXIS_GATEWAY_PORT=str(GATEWAY_PORT),AXIS_PRODUCT_BRAND='i3')
        backend_env.update(AXIS_COMBINED_BRANCH_SECTORS='{}',AXIS_PRODUCT_BRAND='i3')
    db_cmd='mkdir -p /tmp/axis-tls; cp /cert/server.crt /cert/server.key /tmp/axis-tls/; chown -R postgres:postgres /tmp/axis-tls; chmod 600 /tmp/axis-tls/server.key; exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/tmp/axis-tls/server.crt -c ssl_key_file=/tmp/axis-tls/server.key'
    return dict(name=PROJECT,services={
        DBHOST:dict(image='postgres:16-alpine',environment=dict(POSTGRES_USER=dbname,POSTGRES_DB=dbname,POSTGRES_PASSWORD=password),networks=['data'],volumes=[str(tls/'server.crt')+':/cert/server.crt:ro',str(tls/'server.key')+':/cert/server.key:ro','db_data:/var/lib/postgresql/data'],command=['sh','-ec',db_cmd],
            healthcheck=dict(test=['CMD-SHELL','pg_isready -U '+dbname+' -d '+dbname],interval='3s',timeout='4s',retries=40)),
        WORKER:dict(image=backend,pull_policy='never',environment=backend_env,networks=['data','application'],volumes=[str(tls/'ca.crt')+':/cert/ca.crt:ro'],
            healthcheck=dict(test=['CMD','python','-c',"import urllib.request; urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/api/v1/ready/',headers={'Host':'"+HOST+"','X-Forwarded-Proto':'https'}),timeout=3).close()"],interval='5s',timeout='5s',retries=30)),
        'gateway':dict(image=frontend,pull_policy='never',environment=gateway_env,networks=['application','edge'],ports=['127.0.0.1:'+str(PORT)+':'+str(GATEWAY_PORT)]),
    },networks={'data':{'internal':True},'application':{'internal':True},'edge':{}},volumes={'db_data':{}})

def request(path,method='GET',body=None,token=None,host=HOST,origin=None,extra=None):
    # Emulate the hosting ingress after it has terminated public HTTPS. Only
    # the CI loopback port is contacted; PostgreSQL actually requires TLS.
    headers={'Host':host,'Accept':'application/json'}
    if body is not None:headers['Content-Type']='application/json'
    if token:headers['Authorization']='Token '+token
    if origin:headers['Origin']=origin
    if extra:headers.update(extra)
    conn=http.client.HTTPConnection('127.0.0.1',PORT,timeout=15)
    try:
        conn.request(method,path,body=json.dumps(body) if body is not None else None,headers=headers)
        response=conn.getresponse();data=response.read()
        try:value=json.loads(data)
        except (ValueError,UnicodeError):value=None
        return response.status,value,{k.lower():v for k,v in response.getheaders()}
    finally:conn.close()

def expect(result,status,label):
    if result[0] not in (status if isinstance(status,tuple) else (status,)):
        raise AssertionError(label+' returned HTTP '+str(result[0]))
    return result[1]

def ready():
    pending={'/api/v1/ready/','/login'};deadline=time.monotonic()+120
    while pending and time.monotonic()<deadline:
        for path in list(pending):
            try:
                if request(path)[0]==200:pending.remove(path)
            except (OSError,http.client.HTTPException):pass
        if pending:time.sleep(2)
    if pending:raise AssertionError('Hosted retail startup timed out: '+', '.join(sorted(pending)))

def main():
    if os.environ.get('AXIS_DISPOSABLE_RETAIL_CLOUD_CI')!='1':
        raise SystemExit('Disposable CI only; never run against a client.')
    backend=os.environ['AXIS_CI_CLOUD_BACKEND'];frontend=os.environ['AXIS_CI_CLOUD_FRONTEND']
    tenant=str(uuid.uuid4())
    temp_password='Ci!Aa1-'+secrets.token_hex(24)
    personal_password='Ci!Bb2-'+secrets.token_hex(24)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);path=root/'compose.json'
        path.write_text(json.dumps(spec(root,backend,frontend,tenant)));path.chmod(0o600)
        prefix=['docker','compose','-f',str(path),'-p',PROJECT]
        def compose(args,**kwargs):return run(prefix+args,**kwargs)
        try:
            compose(['config','--quiet'])
            compose(['up','-d','--wait','--wait-timeout','180',DBHOST])
            one=['run','--rm','--no-deps','-T',WORKER,'python','manage.py']
            compose(one+['shell','-c',
                "from django.conf import settings; "
                "host = settings.AXIS_TENANT_HOST; "
                "assert settings.ALLOWED_HOSTS == [host]; "
                "assert settings.CORS_ALLOWED_ORIGINS == ['https://' + host]; "
                "assert settings.CSRF_TRUSTED_ORIGINS == ['https://' + host]; "
                "assert settings.PASSWORD_RESET_FRONTEND_URL == 'https://' + host + '/login'"])
            compose(one+['migrate','--noinput'])
            compose(one+['createcachetable'])
            compose(one+['bootstrap_tenant'],input=json.dumps(dict(tenant_id=tenant,company='Fictional cloud acceptance company',username='retail-admin',password=temp_password)),text=True)
            compose(one+['check_tenant_installation'])
            compose(['up','-d','--wait','--wait-timeout','240',WORKER,'gateway'])
            ready()
            expect(request('/api/v1/ready/',host='unknown.example.test'),404,'unknown host')
            for training_path in ('/retail-demo','/retail-demo/','/retail-demo/anything'):
                demo=request(training_path)
                expect(demo,302,'training redirect '+training_path)
                assert demo[2].get('location')=='/login'
            expect(request('/api/business-entry'),404,'private portal route')
            if REUSE_EXISTING:
                assert expect(request('/product-brand'),200,'combined existing service brand')['brand']=='i3'
            origin='https://'+HOST;path='/api/v1/auth/login/'
            payload={'username':'retail-admin','password':temp_password}
            assert expect(request(path,'POST',payload,origin=origin),409,'first login')['code']=='password_setup_required'
            expect(request(path,'POST',dict(payload,new_password=personal_password,confirmation=personal_password),origin=origin),200,'password setup')
            data=expect(request(path,'POST',{'username':'retail-admin','password':personal_password},origin=origin),200,'retail login')
            token=data['token'];assert data['user']['tenant_id']==tenant and data['user']['deployment_profile']==PROFILE
            session=request('/api/session','POST',{'token':token,'remember':False},origin=origin)
            expect(session,200,'real frontend session')
            cookie=session[2].get('set-cookie','').lower()
            assert 'hms_server_session=' in cookie and 'secure' in cookie and 'httponly' in cookie and 'domain=' not in cookie
            expect(request('/api/session','POST',{'token':token},origin='https://other.example.test'),403,'foreign origin')
            identity=expect(request('/api/v1/auth/me/',token=token,extra={'X-Forwarded-Host':'hotel.example.test','X-Forwarded-Proto':'http'}),200,'forwarded host isolation')
            assert identity['tenant_id']==tenant
            company=expect(request('/api/v1/hotels/',token=token),200,'tenant company record')
            records=company['results'] if isinstance(company,dict) else company
            assert len(records)==1 and records[0]['name']=='Fictional cloud acceptance company'
            expect(request('/api/v1/hospitality-reservations/',token=token),404,'hotel module blocked')
            # No activation of retail transaction gates; no real sales or private data.
            compose(['restart',WORKER,'gateway'])
            ready()
            assert expect(request('/api/v1/auth/me/',token=token),200,'persistent login identity')['tenant_id']==tenant
            print('Hosted '+PROFILE+': PostgreSQL verified TLS, bootstrap, real login, session cookie, host isolation, module boundary and persistence verified.')
        finally:
            subprocess.run(prefix+['down','--volumes','--remove-orphans'],check=False,timeout=120)

if __name__=='__main__':main()

