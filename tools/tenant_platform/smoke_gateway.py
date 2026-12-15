"""Full HTTPS two-tenant gateway test; disposable fixtures only.

Uses real login, first-password setup, bearer tokens, company reads and
Next.js session registration. Secrets are generated per run and never printed.
"""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import secrets
import socket
import ssl
import subprocess
import time
from pathlib import Path
from registry import change_state,render
from provision import NETWORK

PORT=18443
PORTAL='axis-portal.example.test'
PROJECT='axis-ci-gateway'


def compose_spec(image,release):
    return {'name':PROJECT,'services':{
        'frontend':{'image':image,'pull_policy':'never','environment':{
            'AXIS_SHARED_FRONTEND':'1','AXIS_TENANT_ROUTES':(release/'frontend-routes.json').read_text(),
            'AXIS_BUSINESS_PORTAL_HOST':PORTAL,'AXIS_BUSINESS_DIRECTORY':(release/'business-directory.json').read_text(),
            'NEXT_TELEMETRY_DISABLED':'1'},'networks':{'platform':{'aliases':['axis-frontend']}}},
        'gateway':{'image':'caddy:2-alpine','ports':['127.0.0.1:'+str(PORT)+':443'],
            'volumes':[str(release/'Caddyfile')+':/etc/caddy/Caddyfile:ro','caddy_data:/data','caddy_config:/config'],
            'networks':['platform','edge'],'depends_on':['frontend']}},
        'networks':{'platform':{'external':True,'name':NETWORK},'edge':{}},
        'volumes':{'caddy_data':{},'caddy_config':{}}}


class LocalHTTPS(http.client.HTTPSConnection):
    def connect(self):
        raw=socket.create_connection(('127.0.0.1',PORT),timeout=self.timeout)
        self.sock=self._context.wrap_socket(raw,server_hostname=self.host)


def request(ca,host,path,method='GET',body=None,token=None,origin=None,extra=None):
    context=ssl.create_default_context(cafile=str(ca))
    conn=LocalHTTPS(host,timeout=15,context=context)
    headers={'Host':host,'Accept':'application/json'}
    if body is not None:headers['Content-Type']='application/json'
    if token:headers['Authorization']='Token '+token
    if origin is not None:headers['Origin']=origin
    if extra:headers.update(extra)
    try:
        conn.request(method,path,body=json.dumps(body).encode() if body is not None else None,headers=headers)
        res=conn.getresponse()
        data=res.read()
        try:value=json.loads(data)
        except (ValueError,UnicodeError):value=None
        return res.status,value,{k.lower():v for k,v in res.getheaders()}
    finally:conn.close()


def assert_status(res,expected,label):
    if res[0] not in expected:raise AssertionError(label+' returned HTTP '+str(res[0])+'; expected '+str(expected))
    return res[1]


def login(ca,row,temporary):
    host=row['host'];origin='https://'+host
    path='/api/v1/auth/login/'
    original={'username':'tenant-admin','password':temporary}
    res=request(ca,host,path,'POST',original,origin=origin)
    data=assert_status(res,(409,),'temporary login')
    assert data['code']=='password_setup_required' and 'token' not in data
    password='Ci!Aa1-'+secrets.token_hex(24)
    assert_status(request(ca,host,path,'POST',dict(original,new_password=password,confirmation=password),origin=origin),(200,),'password setup')
    data=assert_status(request(ca,host,path,'POST',{'username':'tenant-admin','password':password},origin=origin),(200,),'normal login')
    assert data['user']['tenant_id']==row['id']
    assert data['user']['deployment_profile']==('hospitality' if row['industry']=='hotel' else 'retail_preview')
    assert isinstance(data['token'],str) and len(data['token'])>=32
    return password,data['token']


def company(ca,row,token):
    data=assert_status(request(ca,row['host'],'/api/v1/hotels/',token=token),(200,),'company list')
    records=data['results'] if isinstance(data,dict) else data
    assert len(records)==1 and records[0]['name']==row['name']
    return records[0]['id']


def verify_gateway(db,rows,credentials,root,image):
    # Only called with CI's disposable fixture registry and private network.
    for row,_ in rows:
        change_state(db,row['slug'],'active','ci','Synthetic workspace accepted for disposable gateway smoke only.')
    release=Path(root)/'gateway-release'
    render(db,release)
    caddy=release/'Caddyfile'
    # Test CA; never change generated production certificate policy.
    config=caddy.read_text()
    for row,_ in rows:config=config.replace(row['host']+' {',row['host']+' {\n    tls internal')
    config+=f'\n{PORTAL} {{\n    tls internal\n    reverse_proxy axis-frontend:3000 {{\n        header_up Host {PORTAL}\n        header_up X-Forwarded-Proto https\n    }}\n}}\n'
    caddy.write_text(config)
    compose=Path(root)/'gateway-compose.json'
    compose.write_text(json.dumps(compose_spec(image,release)))
    prefix=['docker','compose','-f',str(compose),'-p',PROJECT]
    def run(args,**kwargs):return subprocess.run(prefix+args,check=True,timeout=300,**kwargs)
    ca=Path(root)/'gateway-ca.crt'
    try:
        run(['config','--quiet'])
        run(['up','-d'])
        # The worker readiness endpoint bypasses Next.js. Wait for both
        # upstreams through trusted HTTPS before running acceptance assertions.
        # Retry only read-only startup probes, never authentication or writes.
        probes=[(row['host'],path) for row,_ in rows
                for path in ('/api/v1/ready/','/login')]
        probes.append((PORTAL,'/api/business-entry'))
        deadline=time.monotonic()+120
        pending=dict.fromkeys(probes,'not attempted')
        while pending and time.monotonic()<deadline:
            try:
                if not ca.exists():
                    run(['cp','gateway:/data/caddy/pki/authorities/local/root.crt',str(ca)],
                        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for host,path in probes:
                    if (host,path) not in pending:continue
                    try:
                        status=request(ca,host,path)[0]
                        if status==200:pending.pop((host,path))
                        else:pending[(host,path)]=f'HTTP {status}'
                    except (OSError,ssl.SSLError,http.client.HTTPException) as exc:
                        pending[(host,path)]=type(exc).__name__
            except subprocess.CalledProcessError:
                pass
            if pending:time.sleep(2)
        if pending:
            details=', '.join(f'{host}{path}: {status}' for (host,path),status in pending.items())
            raise AssertionError('Gateway startup readiness timed out: '+details)
        for row,_ in rows:
            assert_status(request(ca,row['host'],'/api/v1/ready/'),(200,),'gateway readiness')
            assert_status(request(ca,row['host'],'/login'),(200,),'shared frontend login page')
        hotel,retail=[r for r,_ in rows]
        assert assert_status(request(ca,PORTAL,'/api/business-entry'),(200,),'central entry availability')['enabled'] is True
        for row in (hotel,retail):
            result=assert_status(request(ca,PORTAL,'/api/business-entry','POST',{'code':row['slug']},origin='https://'+PORTAL),(200,),'business directory resolution')
            assert result['url']=='https://'+row['host']+'/login'
        assert_status(request(ca,PORTAL,'/api/business-entry','POST',{'code':'unknown'},origin='https://'+PORTAL),(404,),'unknown business code')
        assert_status(request(ca,PORTAL,'/api/business-entry','POST',{'code':retail['slug']},origin='https://'+hotel['host']),(403,),'foreign business-entry origin')
        assert_status(request(ca,PORTAL,'/api/business-entry','POST',{'code':retail['slug'],'password':'not accepted'},origin='https://'+PORTAL),(400,),'portal rejects credentials')
        # Tenant gateway blocks all non-session, non-operational API routes.
        assert_status(request(ca,retail['host'],'/api/business-entry'),(404,),'tenant entry blocked by gateway')
        hp,ht=login(ca,hotel,credentials[hotel['id']])
        rp,rt=login(ca,retail,credentials[retail['id']])
        assert ht!=rt
        assert company(ca,hotel,ht)!=company(ca,retail,rt)
        for own,other,pw,token,foreign in [(hotel,retail,hp,ht,rt),(retail,hotel,rp,rt,ht)]:
            host=own['host'];origin='https://'+host
            assert_status(request(ca,other['host'],'/api/v1/auth/login/','POST',{'username':'tenant-admin','password':pw},origin='https://'+other['host']),(401,),'foreign password')
            assert_status(request(ca,host,'/api/v1/auth/me/',token=foreign),(401,403),'foreign token')
            assert_status(request(ca,host,'/api/v1/hotels/',token=foreign),(401,403),'foreign company read')
            res=request(ca,host,'/api/session','POST',{'token':token,'remember':False},origin=origin)
            assert_status(res,(200,),'same-tenant Next.js session')
            cookie=res[2].get('set-cookie','').lower()
            assert 'hms_server_session=' in cookie and 'httponly' in cookie and 'secure' in cookie and 'domain=' not in cookie
            res=request(ca,host,'/api/session','POST',{'token':foreign},origin=origin)
            assert_status(res,(401,),'foreign Next.js session')
            assert 'set-cookie' not in res[2]
            assert_status(request(ca,host,'/api/session','POST',{'token':token},origin='https://'+other['host']),(403,),'foreign session origin')
            data=assert_status(request(ca,host,'/api/v1/auth/me/',token=token,extra={'X-Forwarded-Host':other['host'],'X-Forwarded-Proto':'http'}),(200,),'gateway overwrites forwarded host')
            assert data['tenant_id']==own['id']
        # Real concurrent requests through the same gateway, not a throughput benchmark.
        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs=[pool.submit(company,ca,hotel if i%2==0 else retail,ht if i%2==0 else rt) for i in range(24)]
            ids=[j.result() for j in jobs]
        assert len(set(ids[::2]))==1 and len(set(ids[1::2]))==1 and ids[0]!=ids[1]
        assert_status(request(ca,hotel['host'],'/api/v1/retail-catalogue/',token=ht),(404,),'hotel retail module denied')
        for path in ('/api/v1/hospitality-reservations/','/api/v1/retail-checkout/quote/','/api/v1/retail-performance/','/api/v1/recipes.json'):
            assert_status(request(ca,retail['host'],path,token=rt),(404,),'restricted retail module denied')
        # Removing one token must not affect the other independent installation.
        assert_status(request(ca,hotel['host'],'/api/v1/auth/logout/','POST',{},token=ht),(204,),'hotel logout')
        assert_status(request(ca,hotel['host'],'/api/v1/auth/me/',token=ht),(401,403),'revoked hotel token')
        assert_status(request(ca,retail['host'],'/api/v1/auth/me/',token=rt),(200,),'retail session remains valid')
        # Unknown SNI cannot fall back to an existing workspace.
        try:request(ca,'unregistered.example.test','/api/v1/ready/')
        except (OSError,ssl.SSLError,http.client.HTTPException):pass
        else:raise AssertionError('Unknown workspace accepted HTTPS connection')
        print('Shared HTTPS frontend, first-login setup, tenant-local credentials, session cookies, direct module denials, concurrent reads and independent logout verified.')
    finally:
        subprocess.run(prefix+['down','--volumes','--remove-orphans'],check=False,timeout=120)
