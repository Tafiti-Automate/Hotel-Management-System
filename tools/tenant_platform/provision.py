"""Prepare and start a new tenant on a dedicated, trusted Docker host.

Never creates or modifies an existing hotel database; no public route deployment.
Run locally as a trusted infrastructure operator, not as a public HTTP endpoint.
"""
import argparse
from contextlib import closing
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import subprocess
import tempfile
from registry import connect,tenant_env,now,SLUG

IMAGE=re.compile(r'axis-backend:[0-9a-f]{40}\Z')
NETWORK='axis-platform-private'

def row_for(db,slug):
    if not SLUG.fullmatch(slug):raise ValueError('Invalid workspace slug.')
    row=db.execute('SELECT * FROM tenant WHERE slug=?',(slug,)).fetchone()
    if not row or row['state']!='pending':raise ValueError('Only a pending new workspace can be provisioned.')
    return row

def project(row):return 'axis-'+row['id'].replace('-','')

def private_dir(path):
    p=Path(path)
    if p.is_symlink() or not p.is_dir() or p.stat().st_mode & 0o077:raise ValueError('Use a private 0700 directory.')
    return p

def private_write(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as stream:stream.write(data)

def spec(row,image,secret):
    if not IMAGE.fullmatch(image):raise ValueError('Use a locally built axis-backend:<40-character git commit> image.')
    dbname='axis_'+row['id'].replace('-','')
    env=tenant_env(row)
    env.update(DJANGO_SETTINGS_MODULE='core.settings.tenant_worker',DJANGO_SECRET_KEY=secret['django'],
        AUDIT_LOG_HMAC_KEY=secret['audit'],DATABASE_URL='postgresql://axis:'+secret['db']+'@db:5432/'+dbname,
        DJANGO_SECURE_SSL_REDIRECT='True')
    # JSON Compose format is valid YAML. No port is published by either service.
    return dict(name=project(row),services={
        'db':dict(image='postgres:16-alpine',environment=dict(POSTGRES_DB=dbname,POSTGRES_USER='axis',POSTGRES_PASSWORD=secret['db']),
            volumes=['postgres_data:/var/lib/postgresql/data'],networks=['database'],restart='unless-stopped',
            healthcheck=dict(test=['CMD-SHELL','pg_isready -U axis -d '+dbname],interval='5s',timeout='4s',retries=20)),
        'backend':dict(image=image,pull_policy='never',environment=env,volumes=['media_data:/app/media'],
            networks={'database':{},'platform':{'aliases':['axis-tenant-'+row['slug']]}},restart='unless-stopped',
            depends_on={'db':{'condition':'service_healthy'}},
            command=['sh','-ec','python manage.py check_tenant_installation && exec gunicorn core.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 60'],
            healthcheck=dict(test=['CMD','python','-c',"import urllib.request; urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/api/v1/ready/', headers={'Host':"+repr(row['host'])+",'X-Forwarded-Host':"+repr(row['host'])+",'X-Forwarded-Proto':'https'}),timeout=3).close()"],interval='10s',timeout='5s',retries=20,start_period='30s'))
        },networks={'database':{'internal':True},'platform':{'external':True,'name':NETWORK}},volumes={'postgres_data':{},'media_data':{}})

def prepare(db,row,root,image,operator):
    # Serialize initial module selection and infrastructure preparation.
    # Read the latest pending row while holding the registry write lock.
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=row_for(db,row['slug'])
        private_dir(root)
        if not IMAGE.fullmatch(image):raise ValueError('Invalid versioned local backend image.')
        dest=Path(root)/project(row)
        if dest.exists():raise ValueError('Provisioning bundle already exists. Reuse the original bundle; never regenerate credentials.')
        if db.execute('SELECT 1 FROM hotel_adoption WHERE tenant_id=?',(row['id'],)).fetchone():raise ValueError('Existing hotel adoption cannot use new-client provisioning.')
        if db.execute('SELECT 1 FROM provisioning WHERE tenant_id=?',(row['id'],)).fetchone():raise ValueError('Provisioning record already exists.')
        secrets_map={k:secrets.token_hex(48) for k in ('db','django','audit')}
        with tempfile.TemporaryDirectory(dir=root,prefix='.prepare-') as tmp:
            out=Path(tmp)/'bundle';out.mkdir(mode=0o700)
            private_write(out/'compose.json',json.dumps(spec(row,image,secrets_map),indent=2))
            private_write(out/'manifest.json',json.dumps(dict(tenant_id=row['id'],slug=row['slug'],host=row['host'],profile=tenant_env(row)['AXIS_DEPLOYMENT_PROFILE'],image=image,project=project(row)),indent=2))
            # Preserve the generated files on a DB write failure rather than ever
            # generating replacement credentials for an already created volume.
            out.rename(dest)
        with db:
            db.execute('INSERT INTO provisioning VALUES (?,?,?,?,?)',(row['id'],image,project(row),'prepared',now()))
            db.execute('INSERT INTO event(tenant_id,action,operator,evidence,happened_at) VALUES (?,?,?,?,?)',(row['id'],'provision_prepared',operator,'Private infrastructure bundle generated; not started.',now()))
        return dest


def read_bundle(db,row,root):
    private_dir(root)
    dest=private_dir(Path(root)/project(row))
    for path in (dest/'manifest.json',dest/'compose.json'):
        if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:raise ValueError('Provisioning files must be private regular files.')
    manifest=json.loads((dest/'manifest.json').read_text())
    record=db.execute('SELECT * FROM provisioning WHERE tenant_id=?',(row['id'],)).fetchone()
    if not record or manifest!={'tenant_id':row['id'],'slug':row['slug'],'host':row['host'],'profile':tenant_env(row)['AXIS_DEPLOYMENT_PROFILE'],'image':record['image'],'project':project(row)}:
        raise ValueError('Provisioning bundle does not match current tenant registry.')
    # Validate the exact generated Compose contract, not arbitrary commands.
    config=json.loads((dest/'compose.json').read_text())
    db_secret=config['services']['db']['environment']['POSTGRES_PASSWORD']
    env=config['services']['backend']['environment']
    secrets_map={'db':db_secret,'django':env['DJANGO_SECRET_KEY'],'audit':env['AUDIT_LOG_HMAC_KEY']}
    if any(not re.fullmatch(r'[0-9a-f]{96}',v) for v in secrets_map.values()) or len(set(secrets_map.values()))!=3 or config!=spec(row,record['image'],secrets_map):
        raise ValueError('Provisioning configuration changed. Refusing to execute.')
    return dest,record

def docker(args,*,cwd=None,input=None,capture=False):
    # No shell; credentials only through private compose file or stdin.
    return subprocess.run(['docker',*args],cwd=cwd,input=input,text=True,check=True,timeout=600,
        stdout=subprocess.PIPE if capture else None,stderr=subprocess.PIPE if capture else None)

def provision(db,row,root,operator,username,password):
    dest,record=read_bundle(db,row,root)
    if not 3<=len(username)<=150 or not 16<=len(password)<=256:raise ValueError('Administrator username or temporary password length invalid.')
    if record['status']=='verified':raise ValueError('Workspace already verified. Do not rerun bootstrap to reset passwords.')
    docker(['image','inspect',record['image']],capture=True)
    network=json.loads(docker(['network','inspect',NETWORK],capture=True).stdout)
    if len(network)!=1 or network[0].get('Name')!=NETWORK or network[0].get('Driver')!='bridge' or not network[0].get('Internal'):
        raise ValueError('Shared platform network must be an internal Docker bridge.')
    prefix=['compose','-f','compose.json','-p',project(row)]
    def run(args,**kwargs):return docker(prefix+args,cwd=dest,**kwargs)
    run(['config','--quiet'])
    run(['up','-d','--wait','--wait-timeout','120','db'])
    run(['run','--rm','--no-deps','-T','backend','python','manage.py','migrate','--noinput'])
    payload=json.dumps(dict(tenant_id=row['id'],company=row['name'],username=username,password=password))
    run(['run','--rm','--no-deps','-T','backend','python','manage.py','bootstrap_tenant'],input=payload)
    run(['up','-d','--wait','--wait-timeout','240','backend'])
    run(['exec','-T','backend','python','manage.py','check_tenant_installation'])
    with db:
        db.execute("UPDATE provisioning SET status='verified',updated_at=? WHERE tenant_id=?",(now(),row['id']))
        db.execute('INSERT INTO event(tenant_id,action,operator,evidence,happened_at) VALUES (?,?,?,?,?)',(row['id'],'provision_verified',operator,'Private database migration, tenant binding and worker readiness passed. Public routing not deployed.',now()))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registry',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--operator',required=True)
    sub=p.add_subparsers(dest='command',required=True)
    prep=sub.add_parser('prepare');prep.add_argument('slug');prep.add_argument('--image',required=True)
    start=sub.add_parser('start');start.add_argument('slug');start.add_argument('--admin',required=True)
    args=p.parse_args()
    try:
        if not args.operator.strip():raise ValueError('Operator required.')
        with closing(connect(args.registry)) as db:
            row=row_for(db,args.slug)
            if args.command=='prepare':print('Prepared private bundle:',prepare(db,row,args.root,args.image,args.operator))
            else:
                password=getpass.getpass('Temporary client administrator password: ')
                if password!=getpass.getpass('Repeat temporary password: '):raise ValueError('Passwords do not match.')
                provision(db,row,args.root,args.operator,args.admin,password)
                print('Private workspace verified; still pending activation.')
    except (ValueError,OSError,sqlite3.Error,subprocess.SubprocessError) as exc:
        p.exit(1,'Provisioning stopped. No volumes removed. Review the private host logs and retry with the original bundle.\n' if isinstance(exc,subprocess.SubprocessError) else str(exc)+'\n')
if __name__=='__main__':main()
