import {useState,useEffect,useRef} from 'react'
import {useApp} from '../state/AppContext'
import {Search, ReceiptText} from 'lucide-react'
import {readBackendPayload,createBackendRecord,captureSessionGuard,errorMessage} from '../lib/api'
import {pendingKey} from '../features/shared/retailCashRecovery'
import './retail-preview.css'
import './retail-checkout.css'
type Line={offer:string;name:string;quantity:string;remaining:string;gross:string}
type Inspection={id:string;condition:string;status:string;evidence:string;review_note:string;recovered_cost:string;journal_status:string}
type ReturnRow={inspection:Inspection|null;stock_restored:boolean;id:string;receipt:string;name:string;quantity:string;gross:string;tax:string;status:string;disposition:string;reason:string;review_note:string;payout_note:string;journal_status:string}
type Result={enabled:boolean;inspection_enabled:boolean;sale:string|null;lines:Line[];results:ReturnRow[];truncated:boolean}
const root='retail-returns'
const fmt=(v:string)=>Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
export default function RetailReturns(){
 const app=useApp(),manager=app.user.role.toLowerCase()==='general manager',inspector=app.user.role.toLowerCase()==='cost controller'
 const [ref,setRef]=useState(''),[loadedRef,setLoadedRef]=useState(''),[data,setData]=useState<Result|null>(null),[offer,setOffer]=useState(''),[qty,setQty]=useState('1'),[disposition,setDisposition]=useState('damaged'),[reason,setReason]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false)
 const lock=useRef(false),mounted=useRef(true)
 const load=async(value:string)=>{const valid=captureSessionGuard();const r=await readBackendPayload<Result>(root+'?receipt='+encodeURIComponent(value));if(valid()&&mounted.current){setData(r);setLoadedRef(value);setOffer('')}}
 const action=async(fn:()=>Promise<void>)=>{
  if(lock.current)return
  lock.current=true;setBusy(true);setError('');setNotice('')
  const valid=captureSessionGuard()
  try{if(!navigator.locks)throw new Error('Secure browser with Web Locks required.')
   await navigator.locks.request(pendingKey(app.user.id),{ifAvailable:true},async l=>{if(!l)throw new Error('Another tab is processing a cash action.');if(!valid()||!mounted.current)return;await fn()})
  }catch(e){if(valid()&&mounted.current)setError(errorMessage(e))}
  finally{lock.current=false;if(valid()&&mounted.current)setBusy(false)}
 }
 useEffect(()=>{mounted.current=true;const valid=captureSessionGuard();void load('').catch(e=>{if(valid()&&mounted.current)setError(errorMessage(e))});return()=>{mounted.current=false}},[])
 const safeCash=()=>{if(localStorage.getItem(pendingKey(app.user.id))!==null)throw new Error('Resolve pending checkout payment before refund.')}
 const submit=()=>void action(async()=>{safeCash();if(!data?.sale||!offer||loadedRef!==ref.trim())return;const valid=captureSessionGuard()
  await createBackendRecord(root,{sale:data.sale,offer,quantity:qty,disposition,reason,request_key:crypto.randomUUID()})
  if(valid()&&mounted.current){setReason('');setNotice('Return submitted for independent review. Do not pay cash.');await load(loadedRef)}
 })
 const decide=(r:ReturnRow,decision:string)=>void action(async()=>{const note=window.prompt('Independent review evidence (at least 12 characters)');if(!note||note.trim().length<12)return;const valid=captureSessionGuard()
  await createBackendRecord(root+'/'+r.id+'/decision',{decision,note:note.trim()});if(valid()&&mounted.current){setNotice('Decision recorded.');await load(loadedRef)}
 })
 const inspect=(r:ReturnRow)=>void action(async()=>{const condition=window.prompt('Condition: resellable, damaged, expired or defective');if(!condition||!['resellable','damaged','expired','defective'].includes(condition))return;const evidence=window.prompt('Physical inspection and custody evidence (12+ characters)');if(!evidence||evidence.trim().length<12)return;await createBackendRecord(root+'/'+r.id+'/inspection',{condition,evidence:evidence.trim()});await load(loadedRef)})
 const reviewInspection=(r:ReturnRow,decision:string)=>void action(async()=>{const note=window.prompt('Independent inspection review (12+ characters)');if(!note||note.trim().length<12)return;await createBackendRecord(root+'/'+r.id+'/inspection-decision',{decision,note:note.trim()});await load(loadedRef)})
 const restore=(r:ReturnRow)=>void action(async()=>{if(!window.confirm('Confirm approved resellable goods physically returned to original stock location?'))return;await createBackendRecord(root+'/'+r.id+'/restore',{});await load(loadedRef)})
 const payout=(r:ReturnRow)=>void action(async()=>{safeCash()
  // Persist the exact note before sending, and re-read status on every attempt.
  const k='axis-retail-refund-note:'+app.user.id+':'+r.id,existing=localStorage.getItem(k)
  const fresh=await readBackendPayload<Result>(root+'?receipt='+encodeURIComponent(r.receipt))
  const row=fresh.results.find(x=>x.id===r.id)
  if(!row||row.status!=='approved'){if(row?.status==='paid')localStorage.removeItem(k);await load(loadedRef);throw new Error('Return is no longer approved for payout. Do not hand out cash.')}
  const note=existing||window.prompt('Record physical cash payout evidence (12+ characters). Do not pay again after an interrupted response.')
  if(!note||note.trim().length<12)return
  if(!window.confirm('Confirm UGX '+fmt(r.gross)+' has ALREADY been handed to the customer. Do not repeat the physical payout.'))return
  localStorage.setItem(k,note.trim());const valid=captureSessionGuard()
  await createBackendRecord(root+'/'+r.id+'/payout',{confirmed:true,note:note.trim()})
  if(valid()&&mounted.current){localStorage.removeItem(k);setNotice('Refund recorded. Original receipt and inventory unchanged.');await load(loadedRef)}
 })
 return <section className="retail-preview retail-live"><header className="rp-pagehead"><div><h1>Returns & refunds</h1><p>Find original receipts and manage independent refund approvals</p></div><span className={'rp-status '+(data?.enabled?'is-good':'is-warn')}><i/>{data?.enabled?'Refund pilot enabled':'Refund pilot disabled'}</span></header>
 <p className="rp-alert">Same-day, original open till, whole selling-unit cash refunds only. Original sale must be posted by Finance. Damaged or unrecovered stock is never restored to sellable inventory.</p>
 {error&&<p role="alert" className="rc-error">{error}</p>}{notice&&<p role="status" className="rp-success">{notice}</p>}
 <section className="rp-panel"><form className="rc-scan" onSubmit={e=>{e.preventDefault();void action(()=>load(ref.trim()))}}><label>Original receipt number<input value={ref} onChange={e=>{setRef(e.target.value);setOffer('')}} disabled={busy} placeholder="RET-…"/></label><button className="rp-primary" disabled={busy}><Search size={16}/> Find receipt</button><button type="button" disabled={busy} onClick={()=>{setRef('');void action(()=>load(''))}}>All returns</button></form>
 {loadedRef&&!data?.sale&&<p>No matching receipt in your assigned scope.</p>}
 {data?.lines.length? <div className="rp-table"><table><thead><tr><th>Product</th><th>Original qty</th><th>Remaining qty</th><th>Original gross</th></tr></thead><tbody>{data.lines.map(l=><tr key={l.offer}><td>{l.name}</td><td>{l.quantity}</td><td>{l.remaining}</td><td>{fmt(l.gross)}</td></tr>)}</tbody></table></div>:null}
 {!manager&&!inspector&&data?.enabled&&data.sale&&loadedRef===ref.trim()&&<form className="rp-panel" onSubmit={e=>{e.preventDefault();submit()}}><h2>Request partial return</h2><label>Original line<select required value={offer} onChange={e=>setOffer(e.target.value)}><option value="">Select line</option>{data.lines.filter(l=>Number(l.remaining)>=1).map(l=><option key={l.offer} value={l.offer}>{l.name} · remaining {l.remaining}</option>)}</select></label><label>Whole selling units<input type="number" required min="1" step="1" value={qty} onChange={e=>setQty(e.target.value)}/></label><label>Disposition<select value={disposition} onChange={e=>setDisposition(e.target.value)}><option value="damaged">Damaged — no stock recovery</option><option value="not_recovered">Not recovered</option>{data?.inspection_enabled&&<option value="received">Received — segregate for inspection</option>}</select></label><label>Reason and evidence<input required minLength={12} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></label><button className="rp-primary" disabled={busy}>Request approval</button></form>}</section>
 <section className="rp-panel"><div className="rp-heading"><h2><ReceiptText size={19}/> Return register</h2><span className="rp-count">{data?.results.length??0} returns</span></div>{data?.truncated&&<p>Latest 100 only. Filter by original receipt for older entries.</p>}{(data?.results||[]).map(r=><article key={r.id} className="rc-receipt"><strong>{r.receipt} · {r.name} · {r.quantity} units</strong><p>UGX {fmt(r.gross)} · tax reversal {fmt(r.tax)} · {r.status} · {r.disposition}</p><p>{r.reason}{r.review_note?' · Review: '+r.review_note:''}{r.payout_note?' · Payout: '+r.payout_note:''}</p>
 {manager&&r.status==='pending'&&<div className="rc-actions"><button disabled={busy||!data?.enabled} onClick={()=>decide(r,'approved')}>Approve</button><button disabled={busy} onClick={()=>decide(r,'rejected')}>Reject</button></div>}
 {!manager&&!inspector&&r.status==='approved'&&<button disabled={busy||!data?.enabled} onClick={()=>payout(r)}>Record confirmed cash payout</button>}
 {r.status==='paid'&&<p>Paid · GL {r.journal_status} · {r.stock_restored?'Stock restored':'Stock not restored'}</p>}{r.status==='paid'&&r.disposition==='received'&&<><p>{r.inspection?'Inspection: '+r.inspection.condition+' · '+r.inspection.status+' · '+r.inspection.evidence:'Awaiting physical inspection. Keep goods separate from saleable stock.'}</p>{r.inspection?.status==='restored'&&<p>Recovered cost UGX {fmt(r.inspection.recovered_cost)} · GL {r.inspection.journal_status}</p>}{inspector&&!r.inspection&&data?.inspection_enabled&&<button disabled={busy} onClick={()=>inspect(r)}>Record inspection</button>}{manager&&r.inspection?.status==='pending'&&<div className="rc-actions"><button disabled={busy||!data?.inspection_enabled} onClick={()=>reviewInspection(r,'approved')}>Approve inspection</button><button disabled={busy} onClick={()=>reviewInspection(r,'rejected')}>Reject inspection</button></div>}{inspector&&r.inspection?.status==='approved'&&r.inspection.condition==='resellable'&&data?.inspection_enabled&&<button disabled={busy} onClick={()=>restore(r)}>Restore inspected stock</button>}</>}</article>)}{!data?.results.length&&<p>No returns in this view.</p>}</section></section>
}
