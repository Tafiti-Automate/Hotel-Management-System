"""Billing views for the existing authenticated provider console."""
from billing import TIERS,PRESETS,create_plan,create_term,record_payment,invoice_rows,terms,status,metrics,today
from registry import selected_preset

def money(v):return f'UGX {v:,}'

def billing_page(db,csrf):
    from console import page,esc,field,select,hidden
    m=metrics(db)
    body='<div class="heading"><div><h1>Subscriptions & billing</h1><p>Commercial records · Uganda shillings · No automatic payment collection or access suspension.</p></div></div>'
    body+='<div class="metrics">'+''.join(f'<div class="metric"><small>{esc(label)}</small><strong>{esc(value)}</strong></div>' for label,value in [('Contracted monthly equivalent',money(m['contracted_mrr'])),('Current paid-plan terms',m['current_paid_terms']),('Outstanding invoices',money(m['outstanding'])),('Recorded collections this month',money(m['received_month']))])+'</div>'
    body+='<section><h2>Versioned plans</h2><p>Set agreed subscription prices; new versions do not rewrite existing terms. Branch and user limits are contractual, not runtime quotas.</p><form class="stack" method="post" action="/billing/plan">'+hidden('csrf',csrf)+field('Plan code (versioned)','code',extra='required maxlength="48"')+'<label>Plan tier'+select('tier',[(x,x) for x in TIERS])+'</label><label>Module package'+select('preset',[(x,x.replace('_',' ').title()) for x in PRESETS])+'</label>'+''.join(field(label,key,extra='type="number" min="1" required step="1"') for label,key in [('Monthly total UGX','monthly'),('Annual total UGX','annual'),('Contractual branch limit','branches'),('Contractual user limit','users')])+'<button>Create plan version</button></form><div class="table"><table><thead><tr><th>Code</th><th>Tier</th><th>Package</th><th>Monthly</th><th>Annual</th><th>Branches / users</th></tr></thead><tbody>'
    plans=db.execute('SELECT * FROM billing_plan ORDER BY created_at DESC LIMIT 200').fetchall()
    body+=''.join(f'<tr><td>{esc(p["code"])}</td><td>{esc(p["tier"])}</td><td>{esc(p["preset"])}</td><td>{money(p["monthly"])}</td><td>{money(p["annual"])}</td><td>{p["branch_limit"]} / {p["user_limit"]}</td></tr>' for p in plans) or '<tr><td colspan="6">No plans created.</td></tr>'
    body+='</tbody></table></div></section><section><h2>Invoice register</h2><p>Latest 200 invoices. Internal commercial register only; not a fiscal tax invoice.</p><div class="table"><table><thead><tr><th>Business</th><th>Invoice reference</th><th>Due</th><th>Charge</th><th>Paid</th><th>Balance</th></tr></thead><tbody>'
    body+=''.join(f'<tr><td><a href="/business/{esc(r["slug"])}">{esc(r["name"])}</a></td><td>{esc(r["id"])}</td><td>{esc(r["due"])}</td><td>{money(r["amount"])}</td><td>{money(r["paid"])}</td><td>{money(r["amount"]-r["paid"])}</td></tr>' for r in invoice_rows(db)[:200]) or '<tr><td colspan="6">No invoices.</td></tr>'
    body+='</tbody></table></div></section><section><h2>Recent billing audit</h2><div class="table"><table><thead><tr><th>UTC</th><th>Action</th><th>Record</th><th>Operator</th><th>Evidence</th></tr></thead><tbody>'
    body+=''.join('<tr>'+''.join('<td>'+esc(r[k])+'</td>' for k in ('happened_at','action','record_id','operator','evidence'))+'</tr>' for r in db.execute('SELECT * FROM billing_event ORDER BY id DESC LIMIT 100')) or '<tr><td colspan="5">No billing events.</td></tr>'
    return page('Billing',body+'</tbody></table></div></section>',True,csrf)

def business_billing(db,row,csrf):
    from console import esc,field,select,hidden
    records=terms(db,row['id']);label,current=status(records)
    body='<section><h2>Subscription & licensing</h2><p><strong>'+esc(label)+'</strong> · As of '+str(today())+'. Billing status is advisory; workspace access changes require a separate controlled decision.</p>'
    if current:body+='<p>'+esc(current['tier'])+' · '+esc(current['plan_code'])+' · '+esc(current['cycle'])+' · '+esc(current['starts'])+' to '+esc(current['ends'])+' (exclusive) · Contract limits: '+str(current['branch_limit'])+' branches / '+str(current['user_limit'])+' users</p>'
    options=[(r['code'],r['code']+' · '+r['tier']+' · '+money(r['monthly'])+'/month · '+money(r['annual'])+'/year') for r in db.execute('SELECT * FROM billing_plan WHERE preset=? ORDER BY created_at DESC',(selected_preset(row),))]
    if options and row['state']!='suspended':
        body+='<form class="stack" method="post" action="/business/'+esc(row['slug'])+'/subscription">'+hidden('csrf',csrf)+'<label>Compatible plan'+select('code',options)+'</label><label>Billing cycle'+select('cycle',[('monthly','Monthly'),('annual','Annual'),('trial','First-term trial')])+'</label>'+field('Start date','start',str(today()),extra='type="date" required')+field('Trial days (trial only)','trial_days','14',extra='type="number" min="1" max="90" required')+field('Grace days','grace_days','7',extra='type="number" min="0" max="30" required')+'<label>Contract or approval evidence<textarea name="evidence" required minlength="12" maxlength="500"></textarea></label><button>Create subscription term</button></form>'
    else:body+='<p>Create a compatible plan in <a href="/billing">Subscriptions & billing</a>, or resolve suspension.</p>'
    body+='<h3>Term history</h3><div class="table"><table><thead><tr><th>Plan</th><th>Cycle</th><th>Start</th><th>End (exclusive)</th><th>Charge</th><th>Paid</th></tr></thead><tbody>'
    body+=''.join(f'<tr><td>{esc(r["plan_code"])}</td><td>{esc(r["cycle"])}</td><td>{esc(r["starts"])}</td><td>{esc(r["ends"])}</td><td>{money(r["charge"])}</td><td>{money(r["paid"])}</td></tr>' for r in records[:100]) or '<tr><td colspan="6">No terms.</td></tr>'
    body+='</tbody></table></div><h3>Invoices & payment evidence</h3>'
    for r in invoice_rows(db,row['id'])[:100]:
        balance=r['amount']-r['paid']
        body+='<article><p><strong>'+esc(r['id'])+'</strong> · Due '+esc(r['due'])+' · Balance '+money(balance)+'</p>'
        for p in db.execute('SELECT * FROM subscription_payment WHERE invoice_id=? ORDER BY received,created_at',(r['id'],)):
            body+='<p>'+money(p['amount'])+' · '+esc(p['received'])+' · '+esc(p['reference'])+' · '+esc(p['evidence'])+'</p>'
        if balance:
            body+='<form class="stack" method="post" action="/business/'+esc(row['slug'])+'/payment">'+hidden('csrf',csrf)+hidden('invoice',r['id'])+field('Verified payment UGX','amount',extra=f'type="number" min="1" max="{balance}" required')+field('Unique verified payment reference','reference',extra='required maxlength="120"')+field('Received date','received',str(today()),extra='type="date" required')+'<label>Verification evidence<textarea name="evidence" required minlength="12" maxlength="500"></textarea></label><button>Record payment</button></form>'
        body+='</article>'
    return body+'</section>'

def mutate(db,path,form,operator,tenant=None):
    if path=='/billing/plan':
        create_plan(db,form.get('code',''),form.get('tier',''),form.get('preset',''),form.get('monthly',''),form.get('annual',''),form.get('branches',''),form.get('users',''),operator)
    elif path=='/subscription':
        create_term(db,tenant['slug'],form.get('code',''),form.get('cycle',''),form.get('start',''),form.get('trial_days',''),form.get('grace_days',''),form.get('evidence',''),operator)
    elif path=='/payment':
        invoice=form.get('invoice','')
        if not db.execute('SELECT 1 FROM subscription_invoice i JOIN subscription_term t ON t.id=i.term_id WHERE i.id=? AND t.tenant_id=?',(invoice,tenant['id'])).fetchone():raise ValueError('Invoice does not belong to this business.')
        record_payment(db,invoice,form.get('amount',''),form.get('reference',''),form.get('received',''),form.get('evidence',''),operator)
    else:raise ValueError('Unknown billing action.')
