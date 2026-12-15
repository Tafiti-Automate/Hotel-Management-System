"""Provider commercial records. No client-data access or automatic suspension."""
from calendar import monthrange
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal,ROUND_HALF_UP
import re
from uuid import uuid4
from zoneinfo import ZoneInfo

TIERS=('Starter','Professional','Enterprise')
PRESETS=('shared_only','hotel_full','retail_catalogue','retail_checkout','retail_full')
CYCLES=('monthly','annual','trial')
LIMIT=10**12

def now():return datetime.now(timezone.utc).isoformat()
def today():return datetime.now(ZoneInfo('Africa/Kampala')).date()

def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS billing_plan(
        code TEXT PRIMARY KEY, tier TEXT NOT NULL, preset TEXT NOT NULL,
        monthly INTEGER NOT NULL CHECK(monthly>0), annual INTEGER NOT NULL CHECK(annual>0),
        branch_limit INTEGER NOT NULL CHECK(branch_limit>0), user_limit INTEGER NOT NULL CHECK(user_limit>0),
        created_by TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS subscription_term(
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenant(id), plan_code TEXT NOT NULL REFERENCES billing_plan(code),
        cycle TEXT NOT NULL CHECK(cycle IN ('monthly','annual','trial')),
        starts TEXT NOT NULL, ends TEXT NOT NULL CHECK(ends>starts),
        grace_days INTEGER NOT NULL CHECK(grace_days BETWEEN 0 AND 30),
        charge INTEGER NOT NULL CHECK(charge>=0), evidence TEXT NOT NULL,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(tenant_id,starts));
    CREATE TABLE IF NOT EXISTS subscription_invoice(
        id TEXT PRIMARY KEY, term_id TEXT NOT NULL UNIQUE REFERENCES subscription_term(id),
        amount INTEGER NOT NULL CHECK(amount>0), due TEXT NOT NULL,
        issued_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS subscription_payment(
        id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL REFERENCES subscription_invoice(id),
        amount INTEGER NOT NULL CHECK(amount>0), reference TEXT NOT NULL UNIQUE,
        received TEXT NOT NULL, evidence TEXT NOT NULL, recorded_by TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS term_tenant_idx ON subscription_term(tenant_id,starts,ends);
    CREATE INDEX IF NOT EXISTS payment_invoice_idx ON subscription_payment(invoice_id);
    CREATE TABLE IF NOT EXISTS billing_event(
        id INTEGER PRIMARY KEY, action TEXT NOT NULL, record_id TEXT NOT NULL,
        operator TEXT NOT NULL, evidence TEXT NOT NULL, happened_at TEXT NOT NULL);
    """)

def integer(value,minimum,maximum,label):
    v=str(value)
    if not re.fullmatch(r'[0-9]{1,13}',v) or not minimum<=int(v)<=maximum:
        raise ValueError(label+' must be a whole number in the permitted range.')
    return int(v)

def day(value):
    try:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError()
        d=date.fromisoformat(value)
        if not 2000<=d.year<=2100:raise ValueError()
        return d
    except (TypeError,ValueError):raise ValueError('Use an ISO date between 2000 and 2100.')

def note(value):
    value=value.strip()
    if not 12<=len(value)<=500:raise ValueError('Record supporting evidence (12–500 characters).')
    return value

def event(db,action,key,operator,evidence):
    if not operator.strip():raise ValueError('Operator required.')
    db.execute('INSERT INTO billing_event(action,record_id,operator,evidence,happened_at) VALUES (?,?,?,?,?)',(action,key,operator,evidence,now()))

def create_plan(db,code,tier,preset,monthly,annual,branches,users,operator):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{2,47}',code):raise ValueError('Use a unique versioned plan code (3–48 lowercase letters, digits or hyphens).')
    if tier not in TIERS or preset not in PRESETS:raise ValueError('Unknown tier or module package.')
    m=integer(monthly,1,LIMIT,'Monthly price');a=integer(annual,1,LIMIT,'Annual price')
    b=integer(branches,1,10000,'Branch limit');u=integer(users,1,1000000,'User limit')
    with db:
        db.execute('INSERT INTO billing_plan VALUES (?,?,?,?,?,?,?,?,?)',(code,tier,preset,m,a,b,u,operator,now()))
        event(db,'plan_created',code,operator,'Versioned plan created; existing plans unchanged.')

def add_months(d,n):
    year,month=divmod(d.year*12+d.month-1+n,12)
    return date(year,month+1,min(d.day,monthrange(year,month+1)[1]))

def create_term(db,slug,code,cycle,start,trial_days,grace_days,evidence,operator,as_of=None):
    from registry import selected_preset
    as_of=as_of or today()
    start=day(start);evidence=note(evidence)
    if cycle not in CYCLES or start<as_of or start>as_of+timedelta(days=366):raise ValueError('Choose a valid cycle and start date from today to one year ahead.')
    grace=integer(grace_days,0,30,'Grace days')
    with db:
        db.execute('BEGIN IMMEDIATE')
        tenant=db.execute('SELECT * FROM tenant WHERE slug=?',(slug,)).fetchone()
        plan=db.execute('SELECT * FROM billing_plan WHERE code=?',(code,)).fetchone()
        if not tenant or not plan or plan['preset']!=selected_preset(tenant):raise ValueError('Plan must match the registered industry module package.')
        if tenant['state']=='suspended':raise ValueError('Resolve workspace suspension before creating a new term.')
        if cycle=='trial':
            if db.execute('SELECT 1 FROM subscription_term WHERE tenant_id=?',(tenant['id'],)).fetchone():raise ValueError('Trial is allowed only as the first subscription term.')
            end=start+timedelta(days=integer(trial_days,1,90,'Trial days'));charge=0
        else:
            end=add_months(start,1 if cycle=='monthly' else 12)
            charge=plan[cycle]
        # Half-open periods [start,end); renewal may not overlap existing terms.
        if db.execute('SELECT 1 FROM subscription_term WHERE tenant_id=? AND starts<? AND ends>?',(tenant['id'],end.isoformat(),start.isoformat())).fetchone():
            raise ValueError('Subscription periods cannot overlap.')
        last=db.execute('SELECT max(ends) FROM subscription_term WHERE tenant_id=?',(tenant['id'],)).fetchone()[0]
        if last and start.isoformat()<last:raise ValueError('New terms must follow the latest recorded term.')
        key=str(uuid4());ts=now()
        db.execute('INSERT INTO subscription_term VALUES (?,?,?,?,?,?,?,?,?,?,?)',(key,tenant['id'],code,cycle,start.isoformat(),end.isoformat(),grace,charge,evidence,operator,ts))
        if charge:
            invoice=str(uuid4())
            db.execute('INSERT INTO subscription_invoice VALUES (?,?,?,?,?)',(invoice,key,charge,start.isoformat(),ts))
            event(db,'invoice_issued',invoice,operator,'Contract charge in UGX; internal invoice register.')
        event(db,'term_created',key,operator,evidence)
        return key

def invoice_rows(db,tenant_id=None):
    sql="""SELECT i.*,t.tenant_id,t.plan_code,t.starts,t.ends,t.cycle,n.name,n.slug,
        coalesce((SELECT sum(p.amount) FROM subscription_payment p WHERE p.invoice_id=i.id),0) AS paid
        FROM subscription_invoice i JOIN subscription_term t ON t.id=i.term_id JOIN tenant n ON n.id=t.tenant_id"""
    return db.execute(sql+(' WHERE t.tenant_id=?' if tenant_id else '')+' ORDER BY i.due DESC,i.id',(tenant_id,) if tenant_id else ()).fetchall()

def record_payment(db,invoice,amount,reference,received,evidence,operator,as_of=None):
    as_of=as_of or today()
    amount=integer(amount,1,LIMIT,'Payment amount');reference=reference.strip().upper();received=day(received);evidence=note(evidence)
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9._:/-]{2,119}',reference):raise ValueError('Use a unique bank, cash receipt or verified provider reference.')
    if received>as_of:raise ValueError('Payment date cannot be in the future.')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT * FROM subscription_invoice WHERE id=?',(invoice,)).fetchone()
        if not row:raise ValueError('Unknown invoice.')
        prior=db.execute('SELECT * FROM subscription_payment WHERE reference=?',(reference,)).fetchone()
        if prior:
            if (prior['invoice_id'],prior['amount'],prior['received'],prior['evidence'])==(invoice,amount,received.isoformat(),evidence):return prior['id']
            raise ValueError('Payment reference already used with different evidence.')
        paid=db.execute('SELECT coalesce(sum(amount),0) FROM subscription_payment WHERE invoice_id=?',(invoice,)).fetchone()[0]
        if amount>row['amount']-paid:raise ValueError('Payment exceeds invoice balance.')
        key=str(uuid4())
        db.execute('INSERT INTO subscription_payment VALUES (?,?,?,?,?,?,?,?)',(key,invoice,amount,reference,received.isoformat(),evidence,operator,now()))
        event(db,'payment_recorded',key,operator,evidence)
        return key

def terms(db,tenant_id):
    return db.execute("""SELECT t.*,p.tier,p.preset,p.branch_limit,p.user_limit,
      i.id AS invoice_id,coalesce((SELECT sum(x.amount) FROM subscription_payment x WHERE x.invoice_id=i.id),0) AS paid
      FROM subscription_term t JOIN billing_plan p ON p.code=t.plan_code LEFT JOIN subscription_invoice i ON i.term_id=t.id
      WHERE t.tenant_id=? ORDER BY t.starts DESC""",(tenant_id,)).fetchall()

def status(rows,as_of=None):
    d=as_of or today()
    current=next((r for r in rows if day(r['starts'])<=d<day(r['ends'])),None)
    if current:
        if current['cycle']=='trial':return 'Trial',current
        if current['paid']>=current['charge']:return 'Paid',current
        if d<day(current['starts'])+timedelta(days=current['grace_days']):return 'Payment grace',current
        return 'Overdue — review required',current
    expired=next((r for r in rows if day(r['ends'])<=d),None)
    if expired:
        if d<day(expired['ends'])+timedelta(days=expired['grace_days']):return 'Renewal grace',expired
        return 'Expired — review required',expired
    return ('Scheduled',rows[-1]) if rows else ('Not subscribed',None)

def metrics(db,as_of=None):
    d=as_of or today()
    subscriptions=db.execute("""SELECT cycle,charge FROM subscription_term WHERE starts<=? AND ends>? AND cycle!='trial'""",(d.isoformat(),d.isoformat())).fetchall()
    mrr=sum((Decimal(r['charge'])/(12 if r['cycle']=='annual' else 1) for r in subscriptions),Decimal(0))
    invoices=invoice_rows(db)
    received=db.execute('SELECT coalesce(sum(amount),0) FROM subscription_payment WHERE received>=? AND received<=?',(d.replace(day=1).isoformat(),d.isoformat())).fetchone()[0]
    return {'contracted_mrr':int(mrr.quantize(Decimal('1'),rounding=ROUND_HALF_UP)),'current_paid_terms':len(subscriptions),
      'outstanding':sum(r['amount']-r['paid'] for r in invoices),'received_month':received,'invoices':len(invoices)}
