import { OperationalHeader } from '../components/OperationalWorkspace'
import {useState,useEffect,useRef} from 'react'
import {useApp} from '../state/AppContext'
import {Search, ReceiptText} from 'lucide-react'
import {readBackendPayload,createBackendRecord,captureSessionGuard,errorMessage} from '../lib/api'
import {pendingKey} from '../features/shared/retailCashRecovery'
import {useRetailActionDialog} from '../components/RetailActionDialog'
import './retail-preview.css'
import './retail-checkout.css'
type Line={offer:string;name:string;quantity:string;remaining:string;gross:string}
type Inspection={id:string;condition:string;status:string;evidence:string;review_note:string;recovered_cost:string;journal_status:string}
type ReturnRow={till_overdue?:boolean;inspection:Inspection|null;stock_restored:boolean;id:string;receipt:string;name:string;quantity:string;gross:string;tax:string;status:string;disposition:string;reason:string;review_note:string;payout_note:string;journal_status:string}
type Result={enabled:boolean;inspection_enabled:boolean;sale:string|null;lines:Line[];results:ReturnRow[];truncated:boolean}
const root='retail-returns'
const fmt=(v:string)=>Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
export default function RetailReturns(){
 const app=useApp(),manager=app.user.role.toLowerCase()==='general manager',inspector=app.user.role.toLowerCase()==='cost controller'
 const [ref,setRef]=useState(''),[loadedRef,setLoadedRef]=useState(''),[data,setData]=useState<Result|null>(null),[offer,setOffer]=useState(''),[qty,setQty]=useState('1'),[disposition,setDisposition]=useState('damaged'),[reason,setReason]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false)
 const lock=useRef(false),mounted=useRef(true)
 const {ask,isOpen,dialog}=useRetailActionDialog()
 const load=async(value:string)=>{const valid=captureSessionGuard();const r=await readBackendPayload<Result>(root+'?receipt='+encodeURIComponent(value));if(valid()&&mounted.current){setData(r);setLoadedRef(value);setOffer('')}}
 const action=async(fn:()=>Promise<void>)=>{
  if(lock.current||isOpen())return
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
  if(valid()&&mounted.current){setReason('');setNotice('Return submitted for independent review. Do not pay cash.');app.showToast('Return submitted for independent review. Do not pay cash.');await load(loadedRef)}
 })
 const decide=(r:ReturnRow,decision:string)=>void action(async()=>{
  const valid=captureSessionGuard(),approved=decision==='approved',cancelApproved=r.status==='approved'&&decision==='rejected'
  const answer=await ask({title:cancelApproved?'Cancel unpaid overdue return':approved?'Approve return':'Reject return',message:cancelApproved?'Only confirm after checking the cashier and records: no cash was handed to the customer. If cash was paid or payment is uncertain, do not cancel; escalate to Finance.':approved?'Record an independent review before authorizing the refund. No cash is paid by this action.':'Record why this return cannot be approved.',confirmLabel:cancelApproved?'Confirm unpaid cancellation':approved?'Approve return':'Reject return',tone:approved?'primary':'danger',summary:[{label:'Receipt',value:r.receipt},{label:'Refund amount',value:'UGX '+fmt(r.gross)}],evidence:{label:'Independent review evidence',placeholder:'Describe the review findings and decision.'}})
  if(!answer||!valid()||!mounted.current)return
  await createBackendRecord(root+'/'+r.id+'/decision',{decision,note:answer.note,...(cancelApproved?{no_cash_paid:true}:{})})
  if(valid()&&mounted.current){setNotice('Decision recorded.');app.showToast('Decision recorded.');await load(loadedRef)}
 })
 const inspect=(r:ReturnRow)=>void action(async()=>{
  const valid=captureSessionGuard()
  const answer=await ask({title:'Record goods inspection',message:'Inspect the physical goods and record their condition and custody. Keep goods separate until approved for restoration.',confirmLabel:'Save inspection',summary:[{label:'Product',value:r.name},{label:'Quantity',value:r.quantity}],conditions:{label:'Physical condition',options:['resellable','damaged','expired','defective']},evidence:{label:'Inspection and custody evidence',placeholder:'Describe the condition and where the goods are held.'}})
  if(!answer||!valid()||!mounted.current)return
  await createBackendRecord(root+'/'+r.id+'/inspection',{condition:answer.condition,evidence:answer.note})
  if(valid()&&mounted.current){setNotice('Inspection recorded for independent review.');app.showToast('Inspection recorded for independent review.');await load(loadedRef)}
 })
 const reviewInspection=(r:ReturnRow,decision:string)=>void action(async()=>{
  const valid=captureSessionGuard(),approved=decision==='approved'
  const answer=await ask({title:approved?'Approve inspection':'Reject inspection',message:'Record your independent review of the inspection evidence and condition.',confirmLabel:approved?'Approve inspection':'Reject inspection',tone:approved?'primary':'danger',summary:[{label:'Product',value:r.name},{label:'Condition',value:r.inspection?.condition??'—'}],evidence:{label:'Independent inspection review',placeholder:'Describe the review and decision.'}})
  if(!answer||!valid()||!mounted.current)return
  await createBackendRecord(root+'/'+r.id+'/inspection-decision',{decision,note:answer.note})
  if(valid()&&mounted.current){setNotice('Inspection decision recorded.');app.showToast('Inspection decision recorded.');await load(loadedRef)}
 })
 const restore=(r:ReturnRow)=>void action(async()=>{
  const valid=captureSessionGuard()
  if(!await ask({title:'Restore approved stock?',message:'Confirm the approved resellable goods have physically returned to their original stock location.',confirmLabel:'Restore stock',tone:'warning',summary:[{label:'Product',value:r.name},{label:'Quantity',value:r.quantity}]}))return
  if(!valid()||!mounted.current)return
  await createBackendRecord(root+'/'+r.id+'/restore',{})
  if(valid()&&mounted.current){setNotice('Stock restoration recorded.');app.showToast('Stock restoration recorded.');await load(loadedRef)}
 })
 const payout=(r:ReturnRow)=>void action(async()=>{safeCash()
  // Persist the exact note before sending, and re-read status on every attempt.
  const valid=captureSessionGuard(),k='axis-retail-refund-note:'+app.user.id+':'+r.id,existing=localStorage.getItem(k)
  const fresh=await readBackendPayload<Result>(root+'?receipt='+encodeURIComponent(r.receipt))
  if(!valid()||!mounted.current)return
  const row=fresh.results.find(x=>x.id===r.id)
  if(!row||row.status!=='approved'){if(row?.status==='paid')localStorage.removeItem(k);await load(loadedRef);throw new Error('Return is no longer approved for payout. Do not hand out cash.')}
  if(row.gross!==r.gross)throw new Error('Refund amount changed. Refresh before proceeding.')
  const answer=await ask({title:existing?'Recover saved cash payout':'Confirm cash refund',message:'Confirm only if the cash has ALREADY been handed to the customer. Do not repeat a physical payout after an interrupted response.',confirmLabel:'Record confirmed payout',tone:'warning',payment:true,summary:[{label:'Original receipt',value:r.receipt},{label:'Cash already paid',value:'UGX '+fmt(row.gross)}],evidence:{label:'Physical cash payout evidence',placeholder:'Record how and when cash was handed to the customer.',initial:existing??'',readOnly:existing!==null}})
  if(!answer||!valid()||!mounted.current)return
  safeCash()
  if(localStorage.getItem(k)!==existing)throw new Error('Saved payout evidence changed. Refresh before continuing.')
  // Confirm status again after the asynchronous dialog; never record a second payout.
  const current=await readBackendPayload<Result>(root+'?receipt='+encodeURIComponent(r.receipt))
  if(!valid()||!mounted.current)return
  const currentRow=current.results.find(x=>x.id===r.id)
  if(!currentRow||currentRow.status!=='approved'||currentRow.gross!==row.gross){if(currentRow?.status==='paid')localStorage.removeItem(k);await load(loadedRef);throw new Error('Refund status or amount changed. Do not repeat the physical payout.')}
  safeCash()
  if(localStorage.getItem(k)!==existing)throw new Error('Saved payout evidence changed. Refresh before continuing.')
  localStorage.setItem(k,answer.note)
  await createBackendRecord(root+'/'+r.id+'/payout',{confirmed:true,note:answer.note})
  if(valid()&&mounted.current){localStorage.removeItem(k);setNotice('Refund recorded. Original receipt and inventory unchanged.');app.showToast('Refund recorded. Original receipt and inventory unchanged.');await load(loadedRef)}
 })
 return <section className="retail-preview retail-live">{dialog}<OperationalHeader className="rp-pagehead" area="Retail / Returns" title="Returns & refunds" icon="assignment_return" description="Find original receipts and manage independent refund approvals" actions={<span className={'rp-status '+(data?.enabled?'is-good':'is-warn')}><i/>{data?.enabled?'Refund pilot enabled':'Refund pilot disabled'}</span>}/>
 <p className="rp-alert">Same-day, original open till, whole selling-unit cash refunds only. Original sale must be posted by Finance. Damaged or unrecovered stock is never restored to sellable inventory.</p>
 {error&&<p role="alert" className="rc-error">{error}</p>}{notice&&<p role="status" className="rp-success">{notice}</p>}
 <section className="rp-panel"><form className="rc-scan" onSubmit={e=>{e.preventDefault();void action(()=>load(ref.trim()))}}><label>Original receipt number<input value={ref} onChange={e=>{setRef(e.target.value);setOffer('')}} disabled={busy} placeholder="RET-…"/></label><button className="rp-primary" disabled={busy}><Search size={16}/> Find receipt</button><button type="button" disabled={busy} onClick={()=>{setRef('');void action(()=>load(''))}}>All returns</button></form>
 {loadedRef&&!data?.sale&&<p>No matching receipt in your assigned scope.</p>}
 {data?.lines.length? <div className="rp-table"><table><thead><tr><th>Product</th><th>Original qty</th><th>Remaining qty</th><th>Original gross</th></tr></thead><tbody>{data.lines.map(l=><tr key={l.offer}><td>{l.name}</td><td>{l.quantity}</td><td>{l.remaining}</td><td>{fmt(l.gross)}</td></tr>)}</tbody></table></div>:null}
 {!manager&&!inspector&&data?.enabled&&data.sale&&loadedRef===ref.trim()&&<form className="rp-panel" onSubmit={e=>{e.preventDefault();submit()}}><h2>Request partial return</h2><label>Original line<select required value={offer} onChange={e=>setOffer(e.target.value)}><option value="">Select line</option>{data.lines.filter(l=>Number(l.remaining)>=1).map(l=><option key={l.offer} value={l.offer}>{l.name} · remaining {l.remaining}</option>)}</select></label><label>Whole selling units<input type="number" required min="1" step="1" value={qty} onChange={e=>setQty(e.target.value)}/></label><label>Disposition<select value={disposition} onChange={e=>setDisposition(e.target.value)}><option value="damaged">Damaged — no stock recovery</option><option value="not_recovered">Not recovered</option>{data?.inspection_enabled&&<option value="received">Received — segregate for inspection</option>}</select></label><label>Reason and evidence<input required minLength={12} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></label><button className="rp-primary" disabled={busy}>Request approval</button></form>}</section>
 <section className="rp-panel"><div className="rp-heading"><h2><ReceiptText size={19}/> Return register</h2><span className="rp-count">{data?.results.length??0} returns</span></div>{data?.truncated&&<p>Latest 100 only. Filter by original receipt for older entries.</p>}{(data?.results||[]).map(r=><article key={r.id} className="rc-receipt"><strong>{r.receipt} · {r.name} · {r.quantity} units</strong><p>UGX {fmt(r.gross)} · tax reversal {fmt(r.tax)} · {r.status} · {r.disposition}</p><p>{r.reason}{r.review_note?' · Review: '+r.review_note:''}{r.payout_note?' · Payout: '+r.payout_note:''}</p>
 {manager&&r.status==='pending'&&<div className="rc-actions"><button disabled={busy||!data?.enabled} onClick={()=>decide(r,'approved')}>Approve</button><button disabled={busy} onClick={()=>decide(r,'rejected')}>Reject</button></div>}
 {manager&&r.status==='approved'&&r.till_overdue&&<button disabled={busy} onClick={()=>decide(r,'rejected')}>Cancel confirmed unpaid overdue return</button>}
 {!manager&&!inspector&&r.status==='approved'&&<button disabled={busy||!data?.enabled} onClick={()=>payout(r)}>Record confirmed cash payout</button>}
 {r.status==='paid'&&<p>Paid · GL {r.journal_status} · {r.stock_restored?'Stock restored':'Stock not restored'}</p>}{r.status==='paid'&&r.disposition==='received'&&<><p>{r.inspection?'Inspection: '+r.inspection.condition+' · '+r.inspection.status+' · '+r.inspection.evidence:'Awaiting physical inspection. Keep goods separate from saleable stock.'}</p>{r.inspection?.status==='restored'&&<p>Recovered cost UGX {fmt(r.inspection.recovered_cost)} · GL {r.inspection.journal_status}</p>}{inspector&&!r.inspection&&data?.inspection_enabled&&<button disabled={busy} onClick={()=>inspect(r)}>Record inspection</button>}{manager&&r.inspection?.status==='pending'&&<div className="rc-actions"><button disabled={busy||!data?.inspection_enabled} onClick={()=>reviewInspection(r,'approved')}>Approve inspection</button><button disabled={busy} onClick={()=>reviewInspection(r,'rejected')}>Reject inspection</button></div>}{inspector&&r.inspection?.status==='approved'&&r.inspection.condition==='resellable'&&data?.inspection_enabled&&<button disabled={busy} onClick={()=>restore(r)}>Restore inspected stock</button>}</>}</article>)}{!data?.results.length&&<p>No returns in this view.</p>}</section></section>
}
