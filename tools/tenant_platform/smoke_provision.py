"""Disposable two-client Docker integration; never invoke against a real registry."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from registry import connect,register,configure_modules
from provision import prepare,provision,row_for,project,NETWORK

def run(args,**kwargs):
    return subprocess.run(['docker',*args],check=True,text=True,timeout=600,**kwargs)

def main():
    if os.environ.get('AXIS_DISPOSABLE_TENANT_CI')!='1':raise SystemExit('Disposable CI only.')
    image=os.environ['AXIS_CI_BACKEND_IMAGE']
    run(['network','create','--internal',NETWORK])
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);db=connect(root/'registry.sqlite3')
        rows=[]
        credentials={}
        try:
            for slug,name,industry in [('ci-hotel','Fictional Hotel','hotel'),('ci-retail','Fictional Retail','supermarket')]:
                register(db,slug,name,slug+'.example.test',industry,'ci-db-'+slug,'ci')
                row=row_for(db,slug)
                if industry=='supermarket':
                    configure_modules(db,slug,'retail_catalogue','ci',row['updated_at'])
                    row=row_for(db,slug)
                dest=prepare(db,row,root,image,'ci')
                rows.append((row,dest))
                password='Ci!Aa1-'+secrets.token_hex(24)
                credentials[row['id']]=password
                provision(db,row,root,'ci','tenant-admin',password)
            # Verify tenant-local business records and database IDs independently.
            for row,dest in rows:
                prefix=['compose','-f',str(dest/'compose.json'),'-p',project(row)]
                code=("from apps.organization.models import Hotel,TenantInstallation; "
                    "from django.contrib.auth import get_user_model; from django.db import connection; "
                    "m=TenantInstallation.objects.get(pk=1); "
                    "u=get_user_model().objects.get(username='tenant-admin'); "
                    "assert str(m.tenant_id)=="+repr(row['id'])+"; "
                    "assert connection.settings_dict['NAME']=="+repr('axis_'+row['id'].replace('-',''))+"; "
                    "assert list(Hotel.objects.values_list('name',flat=True))==["+repr(row['name'])+"]; "
                    "assert u.must_change_password and not u.is_superuser")
                run(prefix+['exec','-T','backend','python','manage.py','shell','-c',code])
                other=next(r for r,_ in rows if r['id']!=row['id'])
                probe=("import urllib.request, urllib.error; "
                    "req=urllib.request.Request('http://127.0.0.1:8000/api/v1/ready/',headers={'Host':"+repr(other['host'])+",'X-Forwarded-Proto':'https'}); "
                    "exec(\"try:\\n urllib.request.urlopen(req,timeout=4)\\nexcept urllib.error.HTTPError as e:\\n assert e.code==404\\nelse:\\n raise AssertionError('Foreign host accepted')\")")
                run(prefix+['exec','-T','backend','python','-c',probe])
                if row['industry']=='supermarket':
                    # Check the actual restricted worker's HTTP boundary, not
                    # only settings or a mocked middleware call.
                    check = """import urllib.request, urllib.error
def status(path,method='GET'):
    headers={'Host':HOST,'X-Forwarded-Proto':'https'}
    req=urllib.request.Request('http://127.0.0.1:8000'+path,headers=headers,method=method)
    try:
        with urllib.request.urlopen(req,timeout=5) as response:return response.status
    except urllib.error.HTTPError as exc:return exc.code
for path in ('/api/v1/retail-checkout/quote/','/api/v1/retail-performance/','/api/v1/hospitality-reservations/','/api/v1/recipes.json'):
    assert status(path)==404,path
assert status('/api/v1/sales.json','POST')==404
assert status('/api/v1/retail-catalogue/') in (401,403)
assert status('/api/v1/ready/')==200
"""
                    run(prefix+['exec','-T','backend','python','-c','HOST='+repr(row['host'])+'\n'+check])
            assert db.execute("SELECT count(*) FROM provisioning WHERE status='verified'").fetchone()[0]==2
            assert db.execute("SELECT count(*) FROM tenant WHERE state='pending'").fetchone()[0]==2
            print('Two private workers, distinct company records, database bindings and foreign-host rejection verified.')
            if os.environ.get('AXIS_CI_SHARED_FRONTEND_IMAGE'):
                from smoke_gateway import verify_gateway
                verify_gateway(db,rows,credentials,root,os.environ['AXIS_CI_SHARED_FRONTEND_IMAGE'])
        finally:
            db.close()
            for row,dest in rows:
                subprocess.run(['docker','compose','-f',str(dest/'compose.json'),'-p',project(row),'down','--volumes','--remove-orphans'],check=False,timeout=120)
            subprocess.run(['docker','network','rm',NETWORK],check=False,timeout=60)
if __name__=='__main__':main()
