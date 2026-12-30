import {useEffect,useState,type ReactNode} from 'react'
import {OperationalHeader} from '../components/OperationalWorkspace'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import {readBackendPayload,errorMessage} from '../lib/api'
import {useApp} from '../state/AppContext'
import {canAccessRoute} from '../lib/access'
import './front-office-extension.css'

type Folio={id:string;reference:string;guest:string;room:string|null;status:string;arrival:string;departure:string;checked_in_at:string|null;checked_out_at:string|null;checkout_reference:string|null}
type Till={id:string;cashier:string;outlet_name:string;status:string;opened_at:string;closed_at:string|null;opening_float:string;cash_sales:string;cash_refunds:string;cash_deposits:string;expected_cash:string;counted_cash:string|null;variance:string|null;receipt_count:number;mixed_cash:string;tendered:string;change_given:string;note:string}
type Posting={id:string;reference:string;date:string;status:string;posted_at:string|null;journal_reference:string}
type Charge=Posting&{kind:string;description:string;net:string;tax:string;gross:string}
type Credit=Posting&{kind:string;amount:string;target:string}
type Advance=Posting&{amount:string}
type WindowRow={id:string;name:string;kind:string;reference:string;gross:string;posted_settlement:string;balance:string;pending_settlement:string}
export type Statement={folio:Folio;property:{name:string;property:string;legal_name:string;address:string;city:string;country:string;phone:string;email:string;tin:string};generated_at:string;currency:string;charges:Charge[];payments:Credit[];deposits:Advance[];totals:Record<string,string>;windows:WindowRow[];warnings:string[];checkout_blockers:string[];can_print:boolean}
type Page<T>={results:T[];count:number;page:number;pages:number;retrieved_at:string}
const money=(v:string|null|undefined)=>v==null?'—':Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
const dateTime=(v:string|null)=>v?new Intl.DateTimeFormat('en-GB',{timeZone:'Africa/Kampala',dateStyle:'medium',timeStyle:'short'}).format(new Date(v))+' EAT':'—'
function Status({value}:{value:string}){return <span className={'pms-status '+(['posted','closed'].includes(value)?'pms-good':'')}>{value.replaceAll('_',' ')}</span>}
function Metric({label,value}:{label:string;value:ReactNode}){return <div className="pms-metric"><span>{label}</span><strong>{value}</strong></div>}
function Panel({title,children}:{title:string;children:ReactNode}){return <section className="pms-panel"><header><h2>{title}</h2></header><div className="pms-panel-body">{children}</div></section>}
function Table({headers,rows,empty}:{headers:string[];rows:{key:string;cells:ReactNode[]}[];empty:string}){
 return rows.length?<div className="pms-table-scroll" role="region" tabIndex={0} aria-label={headers.join(', ')}>
  <table className="pms-table" role="table"><thead role="rowgroup"><tr role="row">{headers.map(h=><th scope="col" key={h}>{h}</th>)}</tr></thead><tbody role="rowgroup">{rows.map(r=><tr role="row" key={r.key}>{r.cells.map((c,i)=><td role="cell" data-label={headers[i]} key={i} style={{overflowWrap:'anywhere'}}>{c}</td>)}</tr>)}</tbody></table>
 </div>:<p className="pms-empty">{empty}</p>
}
export function StatementView({data}:{data:Statement}){
 const t=data.totals
 return <>
  {data.warnings.length>0&&<div className="pms-alert pms-error" role="alert"><strong>Statement needs Finance review</strong><ul>{data.warnings.map(w=><li key={w}>{w}</li>)}</ul></div>}
  <div className="pms-stay-summary"><div><strong>{data.property.name} · {data.property.property}</strong><p>{data.folio.guest} · Room {data.folio.room||'Unassigned'}</p><p>Stay: {data.folio.arrival} to {data.folio.departure}</p><p>Check-in: {dateTime(data.folio.checked_in_at)} · Check-out: {dateTime(data.folio.checked_out_at)}</p></div><Status value={data.folio.status}/></div>
  <div className="pms-metrics"><Metric label="Net charges (UGX)" value={money(t.net)}/><Metric label="Tax (UGX)" value={money(t.tax)}/><Metric label="Gross charges (UGX)" value={money(t.gross)}/><Metric label="Posted balance (UGX)" value={money(t.balance)}/></div>
  <Panel title="Charge register · UGX"><Table headers={['Business date','Charge / reference','Net','Tax','Gross','Journal']} empty="No charges recorded." rows={data.charges.map(c=>({key:c.id,cells:[c.date,<div><strong>{c.description}</strong><div>{c.reference}</div></div>,money(c.net),money(c.tax),money(c.gross),<Status value={c.status}/>]}))}/></Panel>
  <Panel title="Verified settlements · UGX"><Table headers={['Date','Settlement','Reference','Amount','Journal']} empty="No settlements recorded." rows={data.payments.map(c=>({key:c.id,cells:[c.date,c.kind,c.reference,money(c.amount),<Status value={c.status}/>]}))}/><div className="pms-metrics"><Metric label="Bank payments posted" value={money(t.payments)}/><Metric label="Deposits applied" value={money(t.applied)}/><Metric label="Pending payments" value={money(t.pending_payments)}/></div></Panel>
  <Panel title="Reservation advances · UGX"><Table headers={['Date','Reference','Amount','Journal']} empty="No reservation advances recorded." rows={data.deposits.map(c=>({key:c.id,cells:[c.date,c.reference,money(c.amount),<Status value={c.status}/>]}))}/><div className="pms-metrics"><Metric label="Posted advances" value={money(t.deposits)}/><Metric label="Unapplied advance" value={money(t.unapplied_deposits)}/></div><p className="pms-note">Advances are liabilities until applied; they are not additional sales or folio payments.</p></Panel>
  {data.windows.length>0&&<Panel title="Billing windows · UGX"><Table headers={['Payer','Allocated gross','Posted settlements','Balance','Pending settlements']} empty="" rows={data.windows.map(w=>({key:w.id,cells:[w.name,money(w.gross),money(w.posted_settlement),money(w.balance),money(w.pending_settlement)]}))}/><p className="pms-note">Payer allocations are part of the original guest folio; do not add them to its totals.</p></Panel>}
  {data.checkout_blockers.length>0&&<Panel title="Checkout prerequisites"><ul className="pms-blockers">{data.checkout_blockers.map(w=><li key={w}>{w}</li>)}</ul></Panel>}
  <p className="pms-note">Only posted charges and settlements enter the balance. Pending charges: UGX {money(t.pending_charges)} · Pending advance receipts: UGX {money(t.pending_deposits)} · Pending applications: UGX {money(t.pending_allocations)}. Statement generated {dateTime(data.generated_at)}. Not an EFRIS fiscal invoice.</p>
 </>
}
export function printStatement(data:Statement){
 if(!data.can_print||data.warnings.length)throw new Error('Resolve Finance review warnings before printing.')
 const popup=window.open('','_blank','popup,width=900,height=800')
 if(!popup)throw new Error('Allow pop-ups to open the printable guest statement.')
 popup.opener=null
 const doc=popup.document
 doc.title=(data.folio.status==='closed'?'Final':'Interim')+' guest statement · '+data.folio.reference
 const style=doc.createElement('style')
 style.textContent='@page{size:A4;margin:16mm}*{box-sizing:border-box}body{font:12px/1.5 Arial,sans-serif;color:#172f2b;margin:30px auto;max-width:800px;padding:0 22px}h1{font-size:25px;margin:0 0 6px}h2{font-size:15px;margin:18px 0 8px;border-bottom:1px solid #b6c5bd;padding-bottom:5px}p{margin:5px 0;overflow-wrap:anywhere}table{width:100%;border-collapse:collapse;table-layout:auto;margin:8px 0 16px}thead{display:table-header-group}th,td{text-align:left;padding:7px 5px;border-bottom:1px solid #d8dfdc;overflow-wrap:anywhere;vertical-align:top}th{font-size:11px;background:#f0f4f1}tr{break-inside:avoid}td:not(:first-child){font-variant-numeric:tabular-nums}.total{font-size:15px;font-weight:bold;border-top:2px solid #36514b}.muted{color:#55635e}button{font:inherit;padding:10px 16px;background:#36514b;color:white;border:0;border-radius:6px;cursor:pointer;margin-bottom:16px}@media print{body{margin:0;padding:0;max-width:none}button{display:none}}'
 doc.head.append(style)
 const add=(tag:string,txt:string,parent:HTMLElement=doc.body,cls?:string)=>{const el=doc.createElement(tag);el.textContent=txt;if(cls)el.className=cls;parent.append(el);return el}
 const table=(headers:string[],rows:string[][])=>{const el=doc.createElement('table'),head=doc.createElement('thead'),hr=doc.createElement('tr');for(const h of headers)add('th',h,hr);head.append(hr);el.append(head);const body=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const c of row)add('td',c,tr);body.append(tr)}el.append(body);doc.body.append(el)}
 const print=add('button','Print / Save as PDF') as HTMLButtonElement
 print.type='button';print.addEventListener('click',()=>popup.print())
 add('h1',data.property.name)
 if(data.property.property!==data.property.name)add('p',data.property.property)
 if(data.property.legal_name&&data.property.legal_name!==data.property.name)add('p',data.property.legal_name)
 add('p',[data.property.address,data.property.city,data.property.country].filter(Boolean).join(' · '))
 if(data.property.phone||data.property.email)add('p',[data.property.phone,data.property.email].filter(Boolean).join(' · '))
 if(data.property.tin)add('p','TIN: '+data.property.tin)
 add('h2',data.folio.status==='closed'?'Final guest statement':'Interim guest statement')
 add('p','Reservation: '+data.folio.reference+' | Guest: '+data.folio.guest+' | Room: '+(data.folio.room||'Unassigned'))
 add('p','Stay: '+data.folio.arrival+' to '+data.folio.departure)
 add('p','Check-in: '+dateTime(data.folio.checked_in_at)+' | Check-out: '+dateTime(data.folio.checked_out_at))
 if(data.folio.checkout_reference)add('p','Checkout reference: '+data.folio.checkout_reference)
 add('p','Issued: '+dateTime(data.generated_at)+' | Currency: '+data.currency)
 add('h2','Posted charges')
 table(['Date','Description / reference','Net (UGX)','Tax (UGX)','Gross (UGX)'],data.charges.filter(c=>c.status==='posted').map(c=>[c.date,c.description+' · '+c.reference,money(c.net),money(c.tax),money(c.gross)]))
 add('h2','Posted settlements')
 table(['Date','Type','Reference','Amount (UGX)'],data.payments.filter(c=>c.status==='posted').map(c=>[c.date,c.kind,c.reference,money(c.amount)]))
 const t=data.totals
 table(['Summary','UGX'],[['Net charges',money(t.net)],['Tax',money(t.tax)],['Gross charges',money(t.gross)],['Less verified bank payments',money(t.payments)],['Less advances applied',money(t.applied)],['Outstanding posted balance',money(t.balance)],['Unapplied advances (not deducted)',money(t.unapplied_deposits)]])
 add('p','Outstanding balance: UGX '+money(t.balance),doc.body,'total')
 if(data.windows.length){add('h2','Payer allocation summary (included above)');table(['Payer','Allocated gross','Paid','Balance'],data.windows.map(w=>[w.name,money(w.gross),money(w.posted_settlement),money(w.balance)]))}
 add('p','Pending charges and settlements are excluded from posted totals. Pending charges: UGX '+money(t.pending_charges)+'; payments: UGX '+money(t.pending_payments)+'; advance applications: UGX '+money(t.pending_allocations)+'.',doc.body,'muted')
 add('p','Internal guest statement — not an EFRIS fiscal invoice. Property contact information is current configuration.',doc.body,'muted')
 add('p','Powered by Tafiti Automate',doc.body,'muted')
 popup.focus()
}
function TillView({row}:{row:Till}){
 return <><div className="pms-stay-summary"><div><strong>{row.cashier} · {row.outlet_name}</strong><p>Opened {dateTime(row.opened_at)} · Closed {dateTime(row.closed_at)}</p></div><Status value={row.status}/></div>
 <div className="pms-metrics"><Metric label="Expected cash (UGX)" value={money(row.expected_cash)}/><Metric label="Counted cash (UGX)" value={money(row.counted_cash)}/><Metric label="Variance (UGX)" value={money(row.variance)}/></div>
 <Panel title="Cash custody breakdown · UGX"><Table headers={['Movement','Amount']} empty="" rows={[
 ['Opening float',row.opening_float],['Cash received from sales',row.cash_sales],['Of which mixed tender cash (included)',row.mixed_cash],['Less paid cash refunds',row.cash_refunds],['Reservation advances received',row.cash_deposits],['Expected physical cash',row.expected_cash],['Physical count',row.counted_cash],['Count less expected (variance)',row.variance],['Cash tendered',row.tendered],['Change given',row.change_given]
 ].map(([label,value])=>({key:String(label),cells:[label,money(value)]}))}/></Panel>
 <p className="pms-note">{row.receipt_count} cash-bearing receipts. Opening float and reservation advances are not sales. Count and variance are unavailable until a physical closing count exists. This is cash custody, not confirmation of GL posting or bank reconciliation.</p>
 {row.note&&<p className="pms-note">Shift note: {row.note}</p>}</>
}
export default function FolioControlWorkspace({mode}:{mode:'folio'|'cashier'}){
 const app=useApp(),cash=mode==='cashier'
 const [filter,setFilter]=useState('all'),[search,setSearch]=useState(''),[term,setTerm]=useState(''),[page,setPage]=useState(1),[revision,setRevision]=useState(0)
 const [data,setData]=useState<Page<Folio|Till>|null>(null),[busy,setBusy]=useState(true),[error,setError]=useState('')
 const [selected,setSelected]=useState<string|null>(null),[statement,setStatement]=useState<Statement|null>(null),[till,setTill]=useState<Till|null>(null),[detailError,setDetailError]=useState(''),[detailBusy,setDetailBusy]=useState(false)
 useEffect(()=>{let current=true;setBusy(true);setData(null);setError('');const params=new URLSearchParams({page:String(page),status:filter,search:term});readBackendPayload<Page<Folio|Till>>((cash?'hospitality-cashier-control/':'hospitality-folio-centre/')+'?'+params.toString()).then(r=>{if(current)setData(r)}).catch(e=>{if(current)setError(errorMessage(e))}).finally(()=>{if(current)setBusy(false)});return()=>{current=false}},[cash,page,filter,term,revision])
 useEffect(()=>{if(!selected)return;let current=true;setDetailBusy(true);setStatement(null);setDetailError('');readBackendPayload<Statement>('hospitality-folio-centre/'+selected+'/').then(r=>{if(current)setStatement(r)}).catch(e=>{if(current)setDetailError(errorMessage(e))}).finally(()=>{if(current)setDetailBusy(false)});return()=>{current=false}},[selected])
 const go=(route:string,label:string)=>app.navTo(route,label)
 const close=()=>{setSelected(null);setTill(null);setStatement(null);setDetailBusy(false);setDetailError('')}
 const list=data?.results||[]
 return <div className="pms-extension">
 <OperationalHeader area="Front Office / Finance" title={cash?'Cashier & Shift Reconciliation':'Guest Folios & Billing'} description={cash?'Compare expected till cash with physical counts and review shift variances.':'Find guest folios, verify posted charges and print interim or final guest statements.'} icon={cash?'payments':'receipt_long'} actions={<button className="pms-button" disabled={busy} onClick={()=>setRevision(r=>r+1)}>Refresh</button>}/>
 <div className="pms-actions" style={{marginBottom:16}}>
 {!cash&&canAccessRoute(app.user,'accommodation-billing')&&<button className="pms-button" onClick={()=>go('accommodation-billing','Accommodation Billing')}>Accommodation billing & checkout</button>}
 {!cash&&canAccessRoute(app.user,'front-office-billing-windows')&&<button className="pms-button" onClick={()=>go('front-office-billing-windows','Billing Windows')}>Billing windows</button>}
 {cash&&canAccessRoute(app.user,'front-office-day-close')&&<button className="pms-button" onClick={()=>go('front-office-day-close','Night Audit Preparation')}>Night audit preparation</button>}
 </div>
 <Panel title={cash?'Till sessions':'Guest folio register'}>
 <form className="pms-fields" onSubmit={e=>{e.preventDefault();setPage(1);setTerm(search.trim());setRevision(r=>r+1)}}>
 <label className="pms-field">Search<input aria-label="Search register" value={search} maxLength={120} placeholder={cash?'Cashier or outlet':'Guest, reservation or room'} onChange={e=>setSearch(e.target.value)}/></label>
 <label className="pms-field">Status<select value={filter} onChange={e=>{setFilter(e.target.value);setPage(1)}}><option value="all">All statuses</option><option value="open">Open</option><option value="closed">Closed</option></select></label>
 <button className="pms-button pms-primary" type="submit" disabled={busy}>Search</button>
 <button className="pms-button" type="button" onClick={()=>{setSearch('');setTerm('');setFilter('all');setPage(1);setRevision(r=>r+1)}}>Clear filters</button>
 </form>
 {error&&<div role="alert" className="pms-alert pms-error">{error}<div className="pms-actions"><button className="pms-button" onClick={()=>{setPage(1);setRevision(r=>r+1)}}>Return to first page and retry</button></div></div>}
 {busy?<p className="pms-note" role="status">Retrieving authorized records…</p>:data&&<>
 <p className="pms-note">{data.count.toLocaleString()} {cash?'till sessions':'guest folios'} · Retrieved {dateTime(data.retrieved_at)}</p>
 {cash?<Table headers={['Cashier / outlet','Opened','Status','Expected (UGX)','Counted (UGX)','Variance (UGX)','Review']} empty="No till sessions match your filters." rows={(list as Till[]).map(row=>({key:row.id,cells:[<div><strong>{row.cashier}</strong><div>{row.outlet_name}</div></div>,dateTime(row.opened_at),<Status value={row.status}/>,money(row.expected_cash),money(row.counted_cash),<span style={row.variance!=null&&Number(row.variance)!==0?{color:'#a23a27',fontWeight:700}:undefined}>{money(row.variance)}</span>,<button className="pms-button" onClick={()=>{setDetailError('');setTill(row)}}>View shift</button>]}))}/>:<Table headers={['Reservation / guest','Room','Arrival','Departure','Folio status','Statement']} empty="No guest folios match your filters." rows={(list as Folio[]).map(row=>({key:row.id,cells:[<div><strong>{row.guest}</strong><div>{row.reference}</div></div>,row.room||'—',row.arrival,row.departure,<Status value={row.status}/>,<button className="pms-button" onClick={()=>{setDetailBusy(true);setSelected(row.id)}}>View statement</button>]}))}/>}
 <div className="pms-stay-summary"><button className="pms-button" disabled={page<=1} onClick={()=>setPage(n=>n-1)}>Previous</button><span>Page {data.page} of {data.pages}</span><button className="pms-button" disabled={page>=data.pages} onClick={()=>setPage(n=>n+1)}>Next</button></div></>}
 </Panel>
 {(selected||till)&&<FrontOfficeDialog wide title={till?'Shift reconciliation':statement?.folio.status==='closed'?'Final guest statement':'Guest statement'} subtitle={till?till.cashier:statement?.folio.reference} onClose={close} footer={<><button className="hs-button" onClick={close}>Close</button>{statement&&<button className="pms-button pms-primary" disabled={!statement.can_print} onClick={()=>{try{setDetailError('');printStatement(statement)}catch(e){setDetailError(errorMessage(e))}}}>Print {statement.folio.status==='closed'?'final':'interim'} statement</button>}</>}>
 {detailError&&<p role="alert" className="pms-alert pms-error">{detailError}</p>}{detailBusy&&selected&&<p role="status" className="pms-note">Retrieving statement…</p>}
 {statement&&<StatementView data={statement}/>}
 {till&&<><p className="pms-note">Snapshot retrieved {dateTime(data?.retrieved_at||null)}. Refresh the register for current cash custody.</p><TillView row={till}/></>}
 </FrontOfficeDialog>}
 </div>
}
