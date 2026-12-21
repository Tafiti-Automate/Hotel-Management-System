"""Provider-only tenant registry and deterministic gateway release generator.

The registry holds no credentials. Provision each private worker/database
separately; activation requires operator-recorded acceptance evidence.
"""
import argparse
from contextlib import closing
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
from uuid import uuid4

SLUG=re.compile(r'[a-z0-9][a-z0-9-]{0,47}\Z')
HOST=re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\Z')
DB=re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.:-]{2,159}\Z')
PROFILES={'hotel':'hospitality','supermarket':'retail_preview','retail_shop':'retail_preview','combined':'combined'}

PRODUCT_BRANDS={'tafiti':'Tafiti AXIS','i3':'I3 Solutions'}

PRESET_OPTIONS={
    'combined':{'combined_full':'Hotel and supermarket suite','shared_only':'Shared ERP only'},
    'hotel':{'hotel_full':'Full hospitality suite','shared_only':'Shared ERP only'},
    'supermarket':{'retail_full':'Full retail suite','retail_checkout':'Retail checkout and returns','retail_catalogue':'Retail catalogue and devices','shared_only':'Shared ERP only'},
    'retail_shop':{'retail_full':'Full retail suite','retail_checkout':'Retail checkout and returns','retail_catalogue':'Retail catalogue and devices','shared_only':'Shared ERP only'},
}
DEFAULT_PRESET={'hotel':'hotel_full','supermarket':'retail_full','retail_shop':'retail_full','combined':'combined_full'}

def selected_brand(row):
    brand=row['product_brand'] if 'product_brand' in row.keys() else 'tafiti'
    if brand not in PRODUCT_BRANDS:raise ValueError('Invalid product branding configuration.')
    return brand

def selected_preset(row):
    value=row['module_preset'] if 'module_preset' in row.keys() else ''
    return value or DEFAULT_PRESET[row['industry']]

def configure_modules(db,slug,preset,operator,expected_updated_at):
    if not operator.strip():raise ValueError('Operator required.')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT * FROM tenant WHERE slug=?',(slug,)).fetchone()
        if not row or row['state']!='pending':raise ValueError('Only pending workspaces can change initial module configuration.')
        if row['updated_at']!=expected_updated_at:raise ValueError('Workspace changed. Reload and review current state.')
        if db.execute('SELECT 1 FROM provisioning WHERE tenant_id=?',(row['id'],)).fetchone() or db.execute('SELECT 1 FROM hotel_adoption WHERE tenant_id=?',(row['id'],)).fetchone():raise ValueError('Provisioning or adoption has started; module changes require a controlled upgrade.')
        if preset not in PRESET_OPTIONS[row['industry']]:raise ValueError('Invalid module configuration for industry.')
        if selected_preset(row)==preset:return
        ts=now()
        db.execute('UPDATE tenant SET module_preset=?,updated_at=? WHERE id=?',(preset,ts,row['id']))
        db.execute('INSERT INTO event(tenant_id,action,operator,evidence,happened_at) VALUES (?,?,?,?,?)',(row['id'],'modules_configured',operator,'Initial module preset: '+preset,ts))

def now():return datetime.now(timezone.utc).isoformat()

def connect(path):
    path=Path(path)
    if not path.exists():
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:
        raise ValueError('Registry must be a private regular file (0600).')
    db=sqlite3.connect(path,timeout=20)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript("""
    CREATE TABLE IF NOT EXISTS tenant(
        id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        host TEXT NOT NULL UNIQUE, industry TEXT NOT NULL,
        database_ref TEXT NOT NULL UNIQUE,
        state TEXT NOT NULL CHECK(state IN ('pending','active','suspended')),
        evidence TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS provisioning(
        tenant_id TEXT PRIMARY KEY REFERENCES tenant(id), image TEXT NOT NULL,
        project TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('prepared','verified')),
        updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS hotel_adoption(
        tenant_id TEXT PRIMARY KEY REFERENCES tenant(id), manifest_sha256 TEXT NOT NULL UNIQUE,
        archive_sha256 TEXT NOT NULL, table_count INTEGER NOT NULL, row_count INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('shadow_verified','cutover_reviewed')),
        evidence TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS event(
        id INTEGER PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenant(id),
        action TEXT NOT NULL, operator TEXT NOT NULL, evidence TEXT NOT NULL,
        happened_at TEXT NOT NULL);
    """)
    # Retired provider billing tables, if present, are preserved untouched.
    # Upgrade older private registries without rewriting tenant identities.
    with db:
        db.execute("BEGIN IMMEDIATE")
        if "module_preset" not in {r[1] for r in db.execute("PRAGMA table_info(tenant)")}:
            db.execute("ALTER TABLE tenant ADD COLUMN module_preset TEXT NOT NULL DEFAULT ''")
        if 'product_brand' not in {r[1] for r in db.execute('PRAGMA table_info(tenant)')}:
            db.execute("ALTER TABLE tenant ADD COLUMN product_brand TEXT NOT NULL DEFAULT 'tafiti' CHECK(product_brand IN ('tafiti','i3'))")
    return db

def register(db,slug,name,host,industry,database_ref,operator,*,preset='',brand='tafiti'):
    if not SLUG.fullmatch(slug) or slug.endswith('-'):raise ValueError('Invalid workspace slug.')
    if not HOST.fullmatch(host) or len(host)>253:raise ValueError('Use exact lowercase DNS hostname.')
    if industry not in PROFILES:raise ValueError('Unsupported industry.')
    if brand not in PRODUCT_BRANDS:raise ValueError('Unsupported product brand.')
    if preset and preset not in PRESET_OPTIONS[industry]:raise ValueError('Invalid module configuration for industry.')
    if not DB.fullmatch(database_ref):raise ValueError('Database reference must be an opaque infrastructure identifier, not a connection URL.')
    if not name.strip() or len(name)>150 or not operator.strip():raise ValueError('Business name and operator required.')
    key=str(uuid4());ts=now()
    with db:
        db.execute("INSERT INTO tenant(id,slug,name,host,industry,database_ref,state,evidence,created_at,updated_at,module_preset,product_brand) VALUES (?,?,?,?,?,?,'pending','',?,?,?,?)",(key,slug,name.strip(),host,industry,database_ref,ts,ts,preset,brand))
        db.execute("INSERT INTO event(tenant_id,action,operator,evidence,happened_at) VALUES (?,?,?,?,?)",(key,'register',operator,'New workspace registered; initial module preset: '+(preset or DEFAULT_PRESET[industry])+'; brand: '+PRODUCT_BRANDS[brand]+'; not provisioned.',ts))
    return key

def change_state(db,slug,state,operator,evidence,expected_updated_at=None):
    if state not in ('active','suspended') or not operator.strip() or not 20<=len(evidence.strip())<=1000:raise ValueError('Provide operator and documented acceptance/suspension evidence (20–1000 characters).')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT * FROM tenant WHERE slug=?',(slug,)).fetchone()
        if row is None:raise ValueError('Unknown workspace.')
        if expected_updated_at is not None and row['updated_at']!=expected_updated_at:raise ValueError('Workspace changed. Reload and review current state.')
        if row['state']==state:raise ValueError('Workspace already in requested state.')
        if state=='active':
            adoption=db.execute('SELECT state FROM hotel_adoption WHERE tenant_id=?',(row['id'],)).fetchone()
            if adoption and adoption['state']!='cutover_reviewed':raise ValueError('Existing hotel shadow must complete cutover review before activation.')
        db.execute('UPDATE tenant SET state=?,evidence=?,updated_at=? WHERE id=?',(state,evidence.strip(),now(),row['id']))
        db.execute('INSERT INTO event(tenant_id,action,operator,evidence,happened_at) VALUES (?,?,?,?,?)',(row['id'],state,operator,evidence.strip(),now()))

def worker(row):return 'axis-tenant-'+row['slug']+':8000'

def tenant_env(row):
    profile=PROFILES[row['industry']]
    result={'AXIS_TENANT_ID':row['id'],'AXIS_TENANT_HOST':row['host'],'AXIS_DEPLOYMENT_PROFILE':profile,
            'AXIS_RETAIL_ISOLATED_INSTALLATION':'1' if profile in ('retail_preview','combined') else '0',
            'AXIS_RETAIL_CASH_PILOT':'0','AXIS_RETAIL_FEFO_PILOT':'0','AXIS_RETAIL_REFUND_PILOT':'0','AXIS_RETAIL_STOCK_RECOVERY':'0',
            'AXIS_RETAIL_FISCAL_POLICY':'internal_test','DJANGO_ALLOWED_HOSTS':row['host'],
            'DJANGO_CSRF_TRUSTED_ORIGINS':'https://'+row['host'],'CORS_ALLOWED_ORIGINS':'https://'+row['host'],
            'PASSWORD_RESET_FRONTEND_URL':'https://'+row['host']+'/login'}
    # Old default bundles retain their exact configuration. Explicit selections
    # are immutable once provisioning begins.
    if profile=='combined':result['AXIS_COMBINED_BRANCH_SECTORS']='{}'
    if selected_brand(row)!='tafiti':result['AXIS_PRODUCT_BRAND']=selected_brand(row)
    if selected_preset(row)!=DEFAULT_PRESET[row['industry']]:result['AXIS_MODULE_PRESET']=selected_preset(row)
    return result

def render(db,destination):
    target=Path(destination)
    if target.exists():raise ValueError('Release directory already exists. Never overwrite a live routing bundle.')
    rows=list(db.execute('SELECT * FROM tenant ORDER BY slug'))
    active=[r for r in rows if r['state']=='active']
    if not active:raise ValueError('No activated workspaces; refusing to publish an empty gateway.')
    routes={r['host']:{'tenantId':r['id'],'backend':'http://'+worker(r),'profile':PROFILES[r['industry']],**({'brand':selected_brand(r)} if selected_brand(r)!='tafiti' else {})} for r in active}
    blocks=[]
    for r in active:
        h=r['host'];up=worker(r)
        blocks.append(f"""{h} {{
    handle /api/v1/* {{
        reverse_proxy {up} {{
            header_up Host {h}
            header_up X-Forwarded-Host {h}
            header_up X-Forwarded-Proto https
        }}
    }}
    handle /api/session {{
        reverse_proxy axis-frontend:3000 {{
            header_up Host {h}
            header_up X-Forwarded-Host {h}
            header_up X-Forwarded-Proto https
        }}
    }}
    handle /api/* {{
        respond 404
    }}
    handle /media/* {{
        respond 404
    }}
    handle /static/* {{
        respond 404
    }}
    handle {{
        reverse_proxy axis-frontend:3000 {{
            header_up Host {h}
            header_up X-Forwarded-Host {h}
            header_up X-Forwarded-Proto https
        }}
    }}
}}""")
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='.axis-release-') as tmp:
        out=Path(tmp)/'bundle';out.mkdir(mode=0o700)
        (out/'Caddyfile').write_text('\n\n'.join(blocks)+'\n')
        (out/'frontend-routes.json').write_text(json.dumps(routes,indent=2)+'\n')
        (out/'business-directory.json').write_text(json.dumps({r['slug']:r['host'] for r in active},indent=2)+'\n')
        for r in rows:
            (out/(r['slug']+'.env.json')).write_text(json.dumps(tenant_env(r),indent=2)+'\n')
        (out/'registry.json').write_text(json.dumps([dict(r) for r in rows],indent=2)+'\n')
        out.rename(target)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--registry',required=True,type=Path)
    sub=p.add_subparsers(dest='command',required=True)
    reg=sub.add_parser('register')
    for key in ('slug','name','host','database-ref','operator'):reg.add_argument('--'+key,required=True)
    reg.add_argument('--industry',choices=PROFILES,required=True)
    reg.add_argument('--brand',choices=PRODUCT_BRANDS,default='tafiti',help='Product identity for this tenant; defaults to Tafiti AXIS.')
    reg.add_argument('--preset',choices=sorted({p for options in PRESET_OPTIONS.values() for p in options}),default='',help='Optional initial modules; defaults to full industry suite.')
    for cmd in ('activate','suspend'):
        s=sub.add_parser(cmd);s.add_argument('slug');s.add_argument('--operator',required=True);s.add_argument('--evidence',required=True)
    sub.add_parser('list')
    modules=sub.add_parser('modules');modules.add_argument('slug');modules.add_argument('--preset',required=True);modules.add_argument('--operator',required=True)
    env=sub.add_parser('worker-config');env.add_argument('slug')
    bundle=sub.add_parser('render');bundle.add_argument('destination',type=Path)
    a=p.parse_args()
    try:
        with closing(connect(a.registry)) as db:
            if a.command=='register':print(register(db,a.slug,a.name,a.host,a.industry,a.database_ref,a.operator,preset=a.preset,brand=a.brand))
            elif a.command in ('activate','suspend'):change_state(db,a.slug,'active' if a.command=='activate' else 'suspended',a.operator,a.evidence)
            elif a.command=='list':print(json.dumps([dict(r) for r in db.execute('SELECT * FROM tenant ORDER BY slug')],indent=2))
            elif a.command=='modules':
                row=db.execute('SELECT * FROM tenant WHERE slug=?',(a.slug,)).fetchone()
                if not row:raise ValueError('Unknown workspace.')
                configure_modules(db,a.slug,a.preset,a.operator,row['updated_at'])
                print('Initial module configuration saved.')
            elif a.command=='worker-config':
                row=db.execute('SELECT * FROM tenant WHERE slug=?',(a.slug,)).fetchone()
                if not row:raise ValueError('Unknown workspace.')
                print(json.dumps(tenant_env(row),indent=2))
            else:render(db,a.destination)
    except (ValueError,sqlite3.Error,OSError) as exc:p.exit(1,str(exc)+'\n')

if __name__=='__main__':main()
