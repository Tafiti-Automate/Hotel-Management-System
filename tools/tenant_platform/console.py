"""Private provider console. Bind only to IPv4 loopback; use an SSH tunnel."""
import argparse
from contextlib import closing
import getpass
import hashlib
import hmac
import html
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import time
from urllib.parse import parse_qs,quote
from wsgiref.simple_server import make_server
from registry import connect, register, change_state, render, tenant_env, PROFILES, SLUG, PRESET_OPTIONS, selected_preset, configure_modules, PRODUCT_BRANDS, selected_brand

COOKIE='axis_provider_session'
STYLE=Path(__file__).with_name('console.css')
IDLE=900
ABSOLUTE=28800
MAX_BODY=16384
STATES=('pending','active','suspended')
INDUSTRIES={'hotel':'Hotel','supermarket':'Supermarket','retail_shop':'Retail shop','combined':'Hotel + supermarket'}

def esc(value):return html.escape(str(value),quote=True)

def private_file(path):
    p=Path(path)
    if p.is_symlink() or not stat.S_ISREG(p.stat().st_mode) or p.stat().st_mode & 0o077:
        raise ValueError('Operator file must be a private regular file (0600).')
    return p

def derive(password,salt):
    return hashlib.scrypt(password.encode('utf-8'),salt=salt,n=16384,r=8,p=1,dklen=32)

def init_operator(path,name,password):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{3,64}',name):raise ValueError('Operator name must be 3–64 letters, digits, dots, underscores or hyphens.')
    if not 16<=len(password)<=256:raise ValueError('Use a unique password of 16–256 characters.')
    salt=secrets.token_bytes(16)
    data={'name':name,'salt':salt.hex(),'digest':derive(password,salt).hex()}
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as out:json.dump(data,out)

def load_operator(path):
    d=json.loads(private_file(path).read_text())
    if not isinstance(d,dict) or not re.fullmatch(r'[A-Za-z0-9_.-]{3,64}',d.get('name','')):raise ValueError('Invalid operator file.')
    salt=bytes.fromhex(d['salt']);digest=bytes.fromhex(d['digest'])
    if len(salt)!=16 or len(digest)!=32:raise ValueError('Invalid operator file.')
    return d['name'],salt,digest

def page(title,body,signed=False,csrf=''):
    nav=''
    if signed:
        nav=f'<nav><a href="/">Businesses</a><a href="/audit">Audit log</a><a href="/releases">Routing releases</a><form method="post" action="/logout">{hidden("csrf",csrf)}<button class="quiet">Sign out</button></form></nav>'
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} | Tafiti AXIS Provider</title><link rel="stylesheet" href="/style.css"></head><body><header><div><strong>TAFITI AXIS</strong><small>Platform administration · Provider only</small></div>{nav}</header><main>{body}</main><footer>Private provider control plane · No client operational data · Registry changes require a routing release and deployment.</footer></body></html>'

def hidden(name,value):return f'<input type="hidden" name="{esc(name)}" value="{esc(value)}">'
def field(label,name,value='',extra=''):
    return f'<label>{esc(label)}<input name="{esc(name)}" value="{esc(value)}" {extra}></label>'
def select(name,options,selected=''):
    return '<select name="'+esc(name)+'">'+''.join(f'<option value="{esc(k)}"'+(' selected' if k==selected else '')+f'>{esc(v)}</option>' for k,v in options)+'</select>'
def tag(state):return '<span class="state '+esc(state)+'">'+esc(state.title())+'</span>'
def notice(text):return f'<p class="notice" role="status">{esc(text)}</p>' if text else ''

class Console:
    def __init__(self,registry,operator_file,releases,port=8765):
        self.registry=Path(registry)
        self.operator,self.salt,self.digest=load_operator(operator_file)
        self.releases=Path(releases)
        self.releases.mkdir(mode=0o700,parents=True,exist_ok=True)
        if self.releases.is_symlink() or self.releases.stat().st_mode & 0o077:raise ValueError('Release directory must be private (0700).')
        with closing(connect(self.registry)):pass
        self.host='127.0.0.1:'+str(port)
        self.origin='http://'+self.host
        self.sessions={}
        self.failures=[]

    def response(self,start,status,body='',kind='text/html; charset=utf-8',extra=()):
        payload=body.encode('utf-8')
        start(status,[('Content-Type',kind),('Content-Length',str(len(payload))),('Cache-Control','no-store'),
            ('Content-Security-Policy',"default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
            ('X-Content-Type-Options','nosniff'),('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),*extra])
        return [payload]

    def redirect(self,start,path,cookie=None):
        headers=[('Location',path)]
        if cookie is not None:headers.append(('Set-Cookie',COOKIE+'='+cookie+'; Path=/; HttpOnly; SameSite=Strict'+('' if cookie else '; Max-Age=0')))
        return self.response(start,'303 See Other',extra=headers)

    def session(self,env):
        now=time.monotonic()
        for k,v in list(self.sessions.items()):
            if now-v['created']>ABSOLUTE or now-v['last']>IDLE:self.sessions.pop(k,None)
        token=''
        for value in env.get('HTTP_COOKIE','').split(';'):
            k,_,v=value.strip().partition('=')
            if k==COOKIE:
                if token:return '',None
                token=v
        session=self.sessions.get(token)
        if session:session['last']=now
        return token,session

    def form(self,env):
        if env.get('CONTENT_TYPE','').split(';')[0]!='application/x-www-form-urlencoded':raise ValueError('Invalid form encoding.')
        n=int(env.get('CONTENT_LENGTH','0'))
        if not 0<n<=MAX_BODY:raise ValueError('Invalid form size.')
        data=parse_qs(env['wsgi.input'].read(n).decode('utf-8'),keep_blank_values=True,max_num_fields=20)
        if any(len(v)!=1 for v in data.values()):raise ValueError('Duplicate form field.')
        return {k:v[0] for k,v in data.items()}

    def login(self,message=''):
        return page('Sign in','<section class="login"><h1>Provider sign in</h1><p>Use your separately provisioned Tafiti Automate operator account. Client passwords are not accepted.</p>'+notice(message)+'<form method="post" action="/login">'+field('Operator','username',extra='required autocomplete="username" maxlength="64"')+field('Password','password',extra='required type="password" autocomplete="current-password" maxlength="256"')+'<button>Sign in</button></form></section>')

    def overview(self,db,csrf,query):
        q=query.get('q',[''])[0][:120];state=query.get('state',[''])[0]
        if state not in STATES:state=''
        industry=query.get('industry',[''])[0]
        if industry not in INDUSTRIES:industry=''
        counts={r['state']:r['n'] for r in db.execute('SELECT state,count(*) n FROM tenant GROUP BY state')}
        params=[];where=[]
        if q:
            where.append('(instr(lower(name),lower(?))>0 OR instr(lower(host),lower(?))>0 OR instr(lower(slug),lower(?))>0)')
            params.extend([q]*3)
        if state:where.append('state=?');params.append(state)
        if industry:where.append('industry=?');params.append(industry)
        clause=' WHERE '+' AND '.join(where) if where else ''
        total=db.execute('SELECT count(*) FROM tenant'+clause,params).fetchone()[0]
        try:index=max(0,min(100000,int(query.get('page',['0'])[0])))
        except ValueError:index=0
        rows=db.execute('SELECT * FROM tenant'+clause+' ORDER BY name,slug LIMIT 50 OFFSET ?',params+[index*50]).fetchall()
        metrics=''.join(f'<div class="metric"><small>{label}</small><strong>{n}</strong></div>' for label,n in [('Registered',sum(counts.values())),('Pending',counts.get('pending',0)),('Active in registry',counts.get('active',0)),('Suspended',counts.get('suspended',0))])
        table=''.join(f'<tr><td><a href="/business/{esc(r["slug"])}"><strong>{esc(r["name"])}</strong></a><small>{esc(r["slug"])} · {esc(PRODUCT_BRANDS[selected_brand(r)])}</small></td><td>{esc(INDUSTRIES[r["industry"]])}<small>{esc(PRESET_OPTIONS[r["industry"]][selected_preset(r)])}</small></td><td>{esc(r["host"])}</td><td>{tag(r["state"])}</td><td>{esc(r["database_ref"])}</td><td><a href="/business/{esc(r["slug"])}">Manage</a></td></tr>' for r in rows)
        if not table:table='<tr><td colspan="6">No matching businesses.</td></tr>'
        pagination=f'<p>Page {index+1} · {total} matching businesses '
        if index:pagination+=f'<a href="/?q={quote(q)}&amp;state={quote(state)}&amp;industry={quote(industry)}&amp;page={index-1}">Previous</a> '
        if (index+1)*50<total:pagination+=f'<a href="/?q={quote(q)}&amp;state={quote(state)}&amp;industry={quote(industry)}&amp;page={index+1}">Next</a>'
        pagination+='</p>'
        body='<div class="heading"><div><h1>Business management</h1><p>Manage hotel, supermarket and retail shop workspaces with direct industry configuration.</p></div><a class="button" href="/new">Register new business</a></div><div class="metrics">'+metrics+'</div>'
        body+='<section><form class="filters" method="get" action="/">'+field('Search business or hostname','q',q,extra='maxlength="120"')+'<label>Status'+select('state',[('', 'All statuses')]+[(s,s.title()) for s in STATES],state)+'</label><label>Industry'+select('industry',[('', 'All industries')]+list(INDUSTRIES.items()),industry)+'</label><button>Filter</button></form><div class="table"><table><thead><tr><th>Business</th><th>Industry</th><th>Hostname</th><th>Registry status</th><th>Database reference</th><th>Action</th></tr></thead><tbody>'+table+'</tbody></table></div>'+pagination+'</section>'
        body+='<p class="muted">An active registry record does not prove a workspace is deployed or reachable. A suspended record does not revoke a running deployment until its route and worker access are removed.</p>'
        return page('Businesses',body,True,csrf)

    def new(self,csrf):
        body='<h1>Register new business</h1><p>Choose the business industry and initial modules. Each independent business needs its own database and backend worker. Registration creates a pending record only.</p><section><form class="stack" method="post" action="/register">'+hidden('csrf',csrf)+field('Registered business name','name',extra='required maxlength="150"')+field('Workspace slug','slug',extra='required pattern="[a-z0-9][a-z0-9-]{0,47}" maxlength="48"')+'<label>Industry'+select('industry',list(INDUSTRIES.items()))+'</label><label>Product branding'+select('brand',list(PRODUCT_BRANDS.items()),'tafiti')+'</label><label>Initial modules'+select('preset',[('', 'Full suite for selected industry'),('hotel_full','Hotel · full hospitality suite'),('combined_full','Combined · hotel and supermarket'),('retail_full','Retail · full suite'),('retail_checkout','Retail · checkout and returns'),('retail_catalogue','Retail · catalogue and devices'),('shared_only','Shared ERP only')])+'</label><p class="muted">Choose the default for full industry functionality, or a compatible reduced configuration.</p>'+field('Exact public hostname','host',extra='required maxlength="253"')+field('Unique infrastructure database reference','database_ref',extra='required maxlength="160"')+'<p class="muted">Enter an opaque reference, not a connection URL, password or database secret.</p><button>Register pending workspace</button></form></section>'
        return page('Register business',body,True,csrf)

    def detail(self,db,row,csrf):
        env=json.dumps(tenant_env(row),indent=2)
        body=f'<a href="/">Back to businesses</a><div class="heading"><div><h1>{esc(row["name"])}</h1><p>{esc(INDUSTRIES[row["industry"]])} · {esc(row["host"])}</p></div>{tag(row["state"])}</div>'
        body+='<section><h2>Workspace identity</h2><dl>'+''.join(f'<dt>{esc(k)}</dt><dd>{esc(v)}</dd>' for k,v in [('Tenant UUID',row['id']),('Workspace slug',row['slug']),('Database reference',row['database_ref']),('Profile',PROFILES[row['industry']]),('Updated',row['updated_at']),('Latest evidence',row['evidence'] or 'Awaiting provisioning')])+'</dl></section>'
        action='suspended' if row['state']=='active' else 'active'
        title='Suspend registry entry' if action=='suspended' else 'Approve activation'
        body+=f'<section><h2>Lifecycle decision</h2><p>Record actual isolation, migration and operational evidence. This changes the registry only, not the running gateway.</p><form class="stack" method="post" action="/business/{esc(row["slug"])}/state">{hidden("csrf",csrf)}{hidden("state",action)}{hidden("updated_at",row["updated_at"])}<label>Decision evidence<textarea required name="evidence" minlength="20" maxlength="1000" rows="4"></textarea></label><label class="check"><input type="checkbox" name="confirm" value="yes" required> I understand that a separate controlled routing release and deployment are required.</label><button class="{ "danger" if action=="suspended" else ""}">{title}</button></form></section>'
        provisioning=db.execute('SELECT * FROM provisioning WHERE tenant_id=?',(row['id'],)).fetchone()
        adoption=db.execute('SELECT * FROM hotel_adoption WHERE tenant_id=?',(row['id'],)).fetchone()
        if adoption:
            body+='<section><h2>Existing hotel migration</h2><p>State: '+esc(adoption['state'])+' · '+str(adoption['table_count'])+' reconciled tables · '+str(adoption['row_count'])+' rows</p><p>Manifest: '+esc(adoption['manifest_sha256'])+'</p><p>'+esc(adoption['evidence'])+'</p><p>Cutover review is an operator attestation. No production routing is changed here.</p></section>'
        body+='<section><h2>Product branding</h2><p>'+esc(PRODUCT_BRANDS[selected_brand(row)])+'</p><p class="muted">Brand is set when a new workspace is registered; changing an existing edition requires a controlled release.</p></section>'
        body+='<section><h2>Industry modules</h2><p>Selected configuration: '+esc(PRESET_OPTIONS[row['industry']][selected_preset(row)])+'</p><p>Shared ERP remains available. Checkout includes returns to protect transaction reconciliation. Role permissions still apply.</p>'
        if row['state']=='pending' and not provisioning and not adoption:
            body+='<form class="stack" method="post" action="/business/'+esc(row['slug'])+'/modules">'+hidden('csrf',csrf)+hidden('updated_at',row['updated_at'])+'<label>Module configuration'+select('preset',list(PRESET_OPTIONS[row['industry']].items()),selected_preset(row))+'</label><button>Save initial configuration</button></form>'
        else:body+='<p>Configuration locked after provisioning, adoption or activation. A controlled infrastructure upgrade is required for changes.</p>'
        body+='</section>'
        if provisioning:
            body+='<section><h2>Infrastructure provisioning</h2><p>Status: '+esc(provisioning['status'])+' · Image: '+esc(provisioning['image'])+' · Project: '+esc(provisioning['project'])+'</p><p>Private worker checks are separate from public routing and client acceptance.</p></section>'
        else:
            body+='<section><h2>Infrastructure provisioning</h2><p>Not prepared. Use the provider provisioning command on the trusted Docker host.</p></section>'
        body+='<section><h2>Non-secret worker configuration</h2><p>Provision and inject independent database credentials, secrets and storage separately. Retail transaction gates are off by default.</p><pre>'+esc(env)+'</pre></section>'
        events=db.execute('SELECT * FROM event WHERE tenant_id=? ORDER BY id DESC LIMIT 50',(row['id'],)).fetchall()
        body+='<section><h2>Recent lifecycle history</h2>'+self.event_table(events)+'</section>'
        return page(row['name'],body,True,csrf)

    def event_table(self,rows):
        items=''.join(f'<tr><td>{esc(r["happened_at"])}</td><td>{esc(r["action"])}</td><td>{esc(r["operator"])}</td><td>{esc(r["evidence"])}</td></tr>' for r in rows)
        return '<div class="table"><table><thead><tr><th>UTC timestamp</th><th>Action</th><th>Operator</th><th>Evidence</th></tr></thead><tbody>'+(items or '<tr><td colspan="4">No events.</td></tr>')+'</tbody></table></div>'

    def releases_page(self,csrf):
        items=[]
        for path in sorted(self.releases.iterdir(),reverse=True):
            if path.is_dir() and not path.is_symlink() and re.fullmatch(r'release-[0-9a-f]{32}',path.name):
                items.append('<li>'+esc(path.name)+' · Generated, deployment not verified</li>')
            if len(items)>=50:break
        body='<h1>Routing releases</h1><p>Generate a versioned, private routing bundle from the current registry. This does not modify a running gateway or create infrastructure.</p><section><form method="post" action="/release">'+hidden('csrf',csrf)+'<label class="check"><input type="checkbox" name="confirm" value="yes" required> I will review the generated routes and deploy them through the controlled release process.</label><button>Generate routing bundle</button></form></section><section><h2>Recent generated bundles</h2><p>Read files on the administration host from the private release directory.</p><ul>'+(''.join(items) or '<li>No bundles generated.</li>')+'</ul></section>'
        return page('Routing releases',body,True,csrf)

    def __call__(self,env,start):
        if env.get('HTTP_HOST')!=self.host:
            return self.response(start,'403 Forbidden',page('Denied','<h1>Invalid host</h1>'))
        method=env.get('REQUEST_METHOD','GET');path=env.get('PATH_INFO','')
        if method not in ('GET','POST'):return self.response(start,'405 Method Not Allowed')
        if method=='GET' and path=='/style.css':return self.response(start,'200 OK',STYLE.read_text(),'text/css; charset=utf-8')
        if method=='POST' and env.get('HTTP_ORIGIN')!=self.origin:return self.response(start,'403 Forbidden',page('Denied','<h1>Invalid request origin</h1>'))
        token,session=self.session(env)
        try:
            if path!='/login' and not session:return self.redirect(start,'/login') if method=='GET' else self.response(start,'401 Unauthorized',self.login('Sign in again.'))
            form=self.form(env) if method=='POST' else {}
            if path=='/login':
                if method=='GET':return self.redirect(start,'/') if session else self.response(start,'200 OK',self.login())
                now=time.monotonic()
                self.failures=[x for x in self.failures if now-x<60]
                if len(self.failures)>=5:return self.response(start,'429 Too Many Requests',self.login('Too many attempts. Try again in one minute.'),extra=[('Retry-After','60')])
                name=form.get('username','');password=form.get('password','')
                valid=len(password)<=256 and hmac.compare_digest(derive(password,self.salt),self.digest) and hmac.compare_digest(name.encode(),self.operator.encode())
                if not valid:
                    self.failures.append(now)
                    return self.response(start,'401 Unauthorized',self.login('Invalid credentials.'))
                self.failures=[]
                self.sessions.pop(token,None)
                if len(self.sessions)>=32:self.sessions.pop(min(self.sessions,key=lambda k:self.sessions[k]['last']))
                new=secrets.token_urlsafe(32);self.sessions[new]={'created':now,'last':now,'csrf':secrets.token_urlsafe(32)}
                return self.redirect(start,'/',new)
            if not session:return self.redirect(start,'/login') if method=='GET' else self.response(start,'401 Unauthorized',self.login('Sign in again.'))
            csrf=session['csrf']
            if method=='POST' and not hmac.compare_digest(form.get('csrf','').encode(),csrf.encode()):return self.response(start,'403 Forbidden',page('Denied','<h1>Invalid form token</h1>',True,csrf))
            if method=='POST' and path=='/logout':
                self.sessions.pop(token,None);return self.redirect(start,'/login','')
            with closing(connect(self.registry)) as db:
                if method=='GET' and path=='/':
                    query=parse_qs(env.get('QUERY_STRING',''),max_num_fields=10)
                    return self.response(start,'200 OK',self.overview(db,csrf,query))
                if method=='GET' and path=='/new':return self.response(start,'200 OK',self.new(csrf))
                if method=='POST' and path=='/register':
                    register(db,form.get('slug',''),form.get('name',''),form.get('host',''),form.get('industry',''),form.get('database_ref',''),self.operator,preset=form.get('preset',''),brand=form.get('brand','tafiti'))
                    return self.redirect(start,'/business/'+form['slug'])
                if method=='GET' and path=='/audit':
                    rows=db.execute('SELECT * FROM event ORDER BY id DESC LIMIT 200').fetchall()
                    return self.response(start,'200 OK',page('Audit log','<h1>Provider audit log</h1><p>Latest 200 registry lifecycle events, UTC.</p><section>'+self.event_table(rows)+'</section>',True,csrf))
                if method=='GET' and path=='/releases':return self.response(start,'200 OK',self.releases_page(csrf))
                if method=='POST' and path=='/release':
                    if form.get('confirm')!='yes':raise ValueError('Confirmation required.')
                    target=self.releases/('release-'+secrets.token_hex(16));render(db,target)
                    return self.redirect(start,'/releases')
                match=re.fullmatch(r'/business/([a-z0-9][a-z0-9-]{0,47})(/state|/modules)?',path)
                if match:
                    slug=match.group(1)
                    row=db.execute('SELECT * FROM tenant WHERE slug=?',(slug,)).fetchone()
                    if row is None:return self.response(start,'404 Not Found',page('Not found','<h1>Workspace not found</h1>',True,csrf))
                    if method=='GET' and not match.group(2):return self.response(start,'200 OK',self.detail(db,row,csrf))
                    if method=='POST' and match.group(2)=='/modules':
                        configure_modules(db,slug,form.get('preset',''),self.operator,form.get('updated_at',''))
                        return self.redirect(start,'/business/'+slug)
                    if method=='POST' and match.group(2)=='/state':
                        if form.get('confirm')!='yes' or not form.get('updated_at'):raise ValueError('Confirmation and current workspace version required.')
                        change_state(db,slug,form.get('state',''),self.operator,form.get('evidence',''),expected_updated_at=form['updated_at'])
                        return self.redirect(start,'/business/'+slug)
            return self.response(start,'404 Not Found',page('Not found','<h1>Page not found</h1>',True,csrf))
        except sqlite3.IntegrityError:
            return self.response(start,'409 Conflict',page('Conflict','<h1>Record conflict</h1><p>A unique record already exists. Check the registered business name, workspace code, hostname or database reference before retrying.</p><a href="/">Back to businesses</a>',bool(session),session['csrf'] if session else ''))
        except (ValueError,UnicodeError) as exc:
            return self.response(start,'400 Bad Request',page('Request rejected','<h1>Request rejected</h1>'+notice(str(exc))+'<a href="/">Return to businesses</a>',bool(session),session['csrf'] if session else ''))
        except (sqlite3.Error,OSError):
            return self.response(start,'503 Service Unavailable',page('Unavailable','<h1>Registry unavailable</h1><p>Check private storage and administration logs.</p>',bool(session),session['csrf'] if session else ''))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    init=sub.add_parser('init-operator');init.add_argument('--file',type=Path,required=True);init.add_argument('--name',required=True)
    serve=sub.add_parser('serve');serve.add_argument('--registry',type=Path,required=True);serve.add_argument('--operator-file',type=Path,required=True);serve.add_argument('--releases',type=Path,required=True);serve.add_argument('--port',type=int,default=8765)
    args=p.parse_args()
    try:
        if args.command=='init-operator':
            password=getpass.getpass('New provider password: ')
            if password!=getpass.getpass('Repeat password: '):raise ValueError('Passwords do not match.')
            init_operator(args.file,args.name,password);print('Private provider operator created.')
        else:
            if not 1024<=args.port<=65535:raise ValueError('Choose an unprivileged loopback port.')
            app=Console(args.registry,args.operator_file,args.releases,args.port)
            with make_server('127.0.0.1',args.port,app) as server:
                print('Provider console listening on '+app.origin+'; local or SSH tunnel only.',flush=True)
                server.serve_forever()
    except (ValueError,OSError,sqlite3.Error) as exc:p.exit(1,str(exc)+'\n')
if __name__=='__main__':main()
