import {useEffect,useRef,useState} from 'react'
import {Clock3,ShieldCheck,RefreshCw} from 'lucide-react'
import {readBackendPayload,createBackendRecord,captureSessionGuard,errorMessage} from '../lib/api'
import {amountCents} from '../features/shared/retailCashRecovery'
import {useRetailActionDialog} from './RetailActionDialog'
import './retail-till-control.css'

type Outlet={store:string;name:string;enabled:boolean;opens_at:string;closes_at:string;can_open:boolean}
type Till={id:string;outlet:string;cashier:string;business_date:string;status:string;trading_state:string;cutoff_at:string;expected_cash:string;closing_count:string|null;variance:string|null;variance_review_pending:boolean;pending_returns?:number;closed_by:string|null;close_note:string;reviewed_by:string|null;review_note:string}
type Data={outlets:Outlet[];tills:Till[];recent_closed?:Till[];can_configure:boolean;can_review:boolean}
const root='retail-till-control'
const fmt=(v:string|null|undefined)=>v==null?'—':'UGX '+Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
const cutoff=(v:string)=>new Intl.DateTimeFormat('en-UG',{timeZone:'Africa/Kampala',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(v))
const status=(t:Till)=>t.variance_review_pending?'Variance review required':t.trading_state==='awaiting_reconciliation'?'Awaiting reconciliation':t.trading_state==='closing_soon'?'Closing soon':t.status==='closed'?'Closed':'Trading open'

function TillAction({t,canReview,commit,busy}:{t:Till;canReview:boolean;commit:(t:Till,count:string)=>void;busy:boolean}){
 const [count,setCount]=useState('')
 const overdue=t.trading_state==='awaiting_reconciliation'
 if(!canReview)return null
 if(overdue&&t.pending_returns)return <p className="rp-alert">Resolve {t.pending_returns} pending or approved return(s) in Retail returns before closing this till.</p>
 if(overdue)return <div className="rtc-till-action"><label>Actual cash counted (UGX)<input inputMode="decimal" value={count} onChange={e=>setCount(e.target.value)} placeholder="Enter physical count"/></label><button disabled={busy||amountCents(count)===null} onClick={()=>commit(t,count)}>Supervisor close</button></div>
 if(t.variance_review_pending)return <button disabled={busy} onClick={()=>commit(t,'')}>Review variance</button>
 return null
}
export default function RetailTillControl(){
 const [data,setData]=useState<Data|null>(null),[selected,setSelected]=useState(''),[enabled,setEnabled]=useState(false),[opens,setOpens]=useState('08:00'),[closes,setCloses]=useState('22:00')
 const [error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false)
 const active=useRef(true),lock=useRef(false),sequence=useRef(0)
 const {ask,dialog}=useRetailActionDialog()
 const load=async()=>{const valid=captureSessionGuard(),id=++sequence.current;try{const res=await readBackendPayload<Data>(root);if(valid()&&active.current&&id===sequence.current)setData(res)}catch(e){if(valid()&&active.current&&id===sequence.current)setError(errorMessage(e))}}
 useEffect(()=>{active.current=true;void load();const timer=window.setInterval(()=>{if(!lock.current&&document.visibilityState==='visible')void load()},30000);return()=>{active.current=false;sequence.current++;window.clearInterval(timer)}},[])
 const choose=(id:string)=>{setSelected(id);const o=data?.outlets.find(x=>x.store===id);if(o){setEnabled(o.enabled);setOpens(o.opens_at);setCloses(o.closes_at)}}
 const run=async(fn:()=>Promise<void>)=>{if(lock.current)return;lock.current=true;setBusy(true);setError('');setNotice('');const valid=captureSessionGuard();try{await fn()}catch(e){if(valid()&&active.current)setError(errorMessage(e))}finally{lock.current=false;if(valid()&&active.current)setBusy(false)}}
 const save=()=>void run(async()=>{const valid=captureSessionGuard();if(!selected||opens>=closes)return
  if(!await ask({title:'Set outlet trading hours',message:'Applies to newly opened tills; existing tills retain their original deadline. Actual cash counts remain mandatory.',confirmLabel:'Save trading hours',summary:[{label:'Outlet',value:data?.outlets.find(x=>x.store===selected)?.name||'Selected outlet'},{label:'Cutoff',value:enabled?opens+'–'+closes:'Midnight business-date cutoff'}]}))return
  if(!valid()||!active.current)return;await createBackendRecord(root,{store:selected,enabled,opens_at:opens,closes_at:closes});if(valid()&&active.current){setNotice('Trading hours saved for new tills.');await load()}
 })
 const commit=(t:Till,count:string)=>void run(async()=>{
  const valid=captureSessionGuard(),close=t.trading_state==='awaiting_reconciliation'
  const answer=await ask({title:close?'Supervisor close overdue till':'Review cash variance',message:close?'Confirm that actual cash has been physically counted and any unresolved payment attempts investigated. No sales or accounting adjustments are invented.':'Record the independent investigation and resolution. This preserves the actual shortage or surplus; no ledger adjustment is posted automatically.',confirmLabel:close?'Confirm actual cash count':'Record variance review',tone:'warning',summary:[{label:'Cashier',value:t.cashier},{label:'Expected cash',value:fmt(t.expected_cash)},{label:close?'Physical count':'Cash variance',value:close?fmt(count):fmt(t.variance)}],evidence:{label:close?'Count and custody evidence':'Investigation and resolution',placeholder:close?'Who counted, why the till was overdue, and where cash is held.':'Explain the difference and approved follow-up.'}})
  if(!answer||!valid()||!active.current)return
  await createBackendRecord(root+'/'+t.id+(close?'/supervisor-close':'/variance-review'),close?{closing_count:count,note:answer.note,confirmed:true}:{note:answer.note})
  if(valid()&&active.current){setNotice(close?'Till closed with recorded physical cash.':'Independent variance review recorded.');await load()}
 })
 return <section className="rp-panel rtc" aria-label="Till closing and reconciliation">{dialog}
  <div className="rp-heading"><div><h2><Clock3 size={19}/> Till closing & reconciliation</h2><p>Trading ends automatically; actual cash custody is closed only after a count.</p></div><button className="rp-outline" disabled={busy} onClick={()=>void load()}><RefreshCw size={15}/> Refresh tills</button></div>
  {error&&<p role="alert" className="rc-error">{error}</p>}{notice&&<p role="status" className="rp-success">{notice}</p>}
  {!data&&!error&&<p>Loading assigned tills…</p>}
  {data&&<>
   <div className="rtc-hours"><h3>Outlet trading hours</h3><p>Kampala local time. If no schedule is enabled, sales stop at midnight. Changes apply to new tills.</p>
    {data.can_configure?<form className="rtc-config" onSubmit={e=>{e.preventDefault();save()}}>
      <label>Outlet<select aria-label="Outlet" required value={selected} onChange={e=>choose(e.target.value)}><option value="">Choose outlet</option>{data.outlets.map(o=><option value={o.store} key={o.store}>{o.name} · {o.enabled?o.opens_at+'–'+o.closes_at:'Midnight cutoff'}</option>)}</select></label>
      <label className="rtc-check"><input type="checkbox" checked={enabled} disabled={!selected} onChange={e=>setEnabled(e.target.checked)}/> Enable scheduled hours</label>
      <label>Open at<input type="time" required disabled={!selected||!enabled} value={opens} onChange={e=>setOpens(e.target.value)}/></label>
      <label>Close at<input type="time" required disabled={!selected||!enabled} value={closes} onChange={e=>setCloses(e.target.value)}/></label>
      <button className="rp-primary" disabled={!selected||opens>=closes||busy}>Save hours</button>
      {opens>=closes&&<p role="alert">Closing must be later than opening on the same day.</p>}
    </form>:<div className="rtc-outlets">{data.outlets.map(o=><p key={o.store}><strong>{o.name}</strong> · {o.enabled?o.opens_at+'–'+o.closes_at:'Midnight cutoff'}</p>)}</div>}
   </div>
   <h3><ShieldCheck size={18}/> Tills requiring attention</h3>
   <div className="rtc-cards">{data.tills.map(t=><article className="rtc-card" key={t.id}><div className="rtc-title"><div><strong>{t.cashier}</strong><small>{t.outlet} · {t.business_date}</small></div><span className={'rp-status '+(t.trading_state==='awaiting_reconciliation'||t.variance_review_pending?'is-warn':'is-good')}>{status(t)}</span></div><div className="rtc-numbers"><div><small>Cutoff</small><strong>{cutoff(t.cutoff_at)}</strong></div><div><small>Expected cash</small><strong>{fmt(t.expected_cash)}</strong></div><div><small>Counted cash</small><strong>{fmt(t.closing_count)}</strong></div><div><small>Variance</small><strong>{fmt(t.variance)}</strong></div></div><TillAction t={t} canReview={data.can_review} commit={commit} busy={busy}/></article>)}</div>
   {!data.tills.length&&<p className="rp-alert">No open tills or unresolved new variances in this property.</p>}
   {data.recent_closed&&data.recent_closed.length>0&&<details><summary>Recent closed tills</summary><div className="rp-table"><table><thead><tr><th>Cashier</th><th>Outlet</th><th>Date</th><th>Count</th><th>Variance</th><th>Closed by</th><th>Review</th></tr></thead><tbody>{data.recent_closed.map(t=><tr key={t.id}><td>{t.cashier}</td><td>{t.outlet}</td><td>{t.business_date}</td><td>{fmt(t.closing_count)}</td><td>{fmt(t.variance)}</td><td>{t.closed_by||'Historical record'}{t.close_note&&<small>{t.close_note}</small>}</td><td>{t.reviewed_by||'—'}{t.review_note&&<small>{t.review_note}</small>}</td></tr>)}</tbody></table></div></details>}
  </>}
 </section>
}
