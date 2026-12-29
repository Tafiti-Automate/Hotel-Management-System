import { OperationalHeader } from '../components/OperationalWorkspace'
import {useState,useEffect,useRef} from 'react'
import {useApp} from '../state/AppContext'
import {Search, ReceiptText,Plus,ChevronRight} from 'lucide-react'
import {readBackendPayload,createBackendRecord,captureSessionGuard,errorMessage} from '../lib/api'
import {pendingKey} from '../features/shared/retailCashRecovery'
import {useRetailActionDialog} from '../components/RetailActionDialog'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import './retail-preview.css'
import './retail-checkout.css'
import './retail-modern.css'
type Line={offer:string;name:string;quantity:string;remaining:string;gross:string}
type Inspection={id:string;condition:string;status:string;evidence:string;review_note:string;recovered_cost:string;journal_status:string}
type ReturnRow={till_overdue?:boolean;inspection:Inspection|null;stock_restored:boolean;id:string;receipt:string;name:string;quantity:string;gross:string;tax:string;status:string;disposition:string;reason:string;review_note:string;payout_note:string;journal_status:string}
type Result={enabled:boolean;inspection_enabled:boolean;sale:string|null;lines:Line[];results:ReturnRow[];truncated:boolean}
const root='retail-returns'
const fmt=(v:string)=>Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
export default function RetailReturns(){
 const app=useApp(),manager=app.user.role.toLowerCase()==='general manager',inspector=app.user.role.toLowerCase()==='cost controller'
 const [ref,setRef]=useState(''),[loadedRef,setLoadedRef]=useState(''),[data,setData]=useState<Result|null>(null),[offer,setOffer]=useState(''),[qty,setQty]=useState('1'),[disposition,setDisposition]=useState('damaged'),[reason,setReason]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false)
 const [requestOpen,setRequestOpen]=useState(false),[detailId,setDetailId]=useState(''),[filter,setFilter]=useState('all')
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
 const submit=()=>void action(async()=>{safeCash();const remaining=data?.lines.find(line=>line.offer===offer)?.remaining;if(!data?.sale||!offer||loadedRef!==ref.trim()||!remaining||!Number.isInteger(Number(qty))||Number(qty)<1||Number(qty)>Number(remaining)||reason.trim().length<12)return;const valid=captureSessionGuard()
  await createBackendRecord(root,{sale:data.sale,offer,quantity:qty,disposition,reason,request_key:crypto.randomUUID()})
  if(valid()&&mounted.current){setReason('');setRequestOpen(false);setNotice('Return submitted for independent review. Do not pay cash.');app.showToast('Return submitted for independent review. Do not pay cash.');await load(loadedRef)}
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
 const selectedReturn=data?.results.find(row=>row.id===detailId)
 const filteredRows=(data?.results||[]).filter(row=>filter==='all'||row.status===filter)
 const canRequest=Boolean(!manager&&!inspector&&data?.enabled&&data.sale&&loadedRef===ref.trim()&&data.lines.some(line=>Number(line.remaining)>=1))
 const selectedLine=data?.lines.find(line=>line.offer===offer)
 const startRequest=()=>{setOffer('');setQty('1');setDisposition('damaged');setReason('');setError('');setNotice('');setRequestOpen(true)}
 return <section className="retail-preview retail-live retail-returns-modern">{dialog}<OperationalHeader className="rp-pagehead" area="Retail / Returns" title="Returns & refunds" icon="assignment_return" description="Find original receipts and manage independent refund approvals" actions={<span className={'rp-status '+(data?.enabled?'is-good':'is-warn')}><i/>{data?.enabled?'Refund pilot enabled':'Refund pilot disabled'}</span>}/>
 <p className="rp-alert">Same-day, original open till, whole selling-unit cash refunds only. Original sale must be posted by Finance. Damaged or unrecovered stock is never restored to sellable inventory.</p>
 {error&&!requestOpen&&!selectedReturn&&<p role="alert" className="rc-error">{error}</p>}{notice&&<p role="status" className="rp-success">{notice}</p>}
 <section className="rp-panel"><form className="rc-scan" onSubmit={e=>{e.preventDefault();void action(()=>load(ref.trim()))}}><label>Original receipt number<input value={ref} onChange={e=>{setRef(e.target.value);setOffer('')}} disabled={busy} placeholder="RET-…"/></label><button className="rp-primary" disabled={busy}><Search size={16}/> Find receipt</button><button type="button" disabled={busy} onClick={()=>{setRef('');void action(()=>load(''))}}>All returns</button></form>
 {loadedRef&&!data?.sale&&<p>No matching receipt in your assigned scope.</p>}
 {data?.lines.length? <div className="rp-table"><table><thead><tr><th>Product</th><th>Original qty</th><th>Remaining qty</th><th>Original gross</th></tr></thead><tbody>{data.lines.map(l=><tr key={l.offer}><td>{l.name}</td><td>{l.quantity}</td><td>{l.remaining}</td><td>{fmt(l.gross)}</td></tr>)}</tbody></table></div>:null}
 {canRequest&&<div className="rc-actions"><button className="rp-primary" disabled={busy} onClick={startRequest}><Plus size={17}/> Request partial return</button></div>}</section>
 {requestOpen&&canRequest&&<FrontOfficeDialog title="Request partial return" subtitle={'Original receipt '+loadedRef} busy={busy||isOpen()} onClose={()=>{setRequestOpen(false);setError('')}} footer={<><button className="rp-outline" disabled={busy} onClick={()=>{setRequestOpen(false);setError('')}}>Cancel</button><button type="submit" form="retail-return-request-form" className="rp-primary" disabled={busy||!selectedLine||!Number.isInteger(Number(qty))||Number(qty)<1||Number(qty)>Number(selectedLine.remaining)||reason.trim().length<12}>Request approval</button></>}>
 {error&&<p role="alert" className="rc-error">{error}</p>}<form id="retail-return-request-form" className="rp-editor-form" onSubmit={e=>{e.preventDefault();submit()}}>
 <p>Request an independently reviewed refund. Do not hand cash to the customer at this stage.</p>
 <label>Original line<select data-dialog-initial-focus required disabled={busy} value={offer} onChange={e=>{setOffer(e.target.value);setQty('1')}}><option value="">Select line</option>{data?.lines.filter(l=>Number(l.remaining)>=1).map(l=><option key={l.offer} value={l.offer}>{l.name} · remaining {l.remaining}</option>)}</select></label>
 <label>Whole selling units<input type="number" required min="1" max={selectedLine?.remaining} step="1" disabled={busy} value={qty} onChange={e=>setQty(e.target.value)}/></label>
 <label>Disposition<select disabled={busy} value={disposition} onChange={e=>setDisposition(e.target.value)}><option value="damaged">Damaged — no stock recovery</option><option value="not_recovered">Not recovered</option>{data?.inspection_enabled&&<option value="received">Received — segregate for inspection</option>}</select></label>
 <label>Reason and evidence<textarea required minLength={12} maxLength={500} disabled={busy} value={reason} onChange={e=>setReason(e.target.value)}/></label></form></FrontOfficeDialog>}
 <section className="rp-panel"><div className="rp-heading"><h2><ReceiptText size={19}/> Return register</h2><span className="rp-count">{data?data.results.length:'—'} returns</span></div>
 <nav className="rc-return-tabs" aria-label="Filter return register">{[['all','All'],['pending','Pending review'],['approved','Approved'],['paid','Paid'],['rejected','Rejected']].map(([key,label])=><button type="button" key={key} className={filter===key?'rp-primary':'rp-outline'} aria-pressed={filter===key} onClick={()=>setFilter(key)}>{label} <span>{data?data.results.filter(row=>key==='all'||row.status===key).length:'—'}</span></button>)}</nav>
 {data?.truncated&&<p>Latest 100 only. Filter by original receipt for older entries.</p>}
 {!data?<p role="status">{error?'Return records unavailable. Search or refresh to retry.':'Loading authorized returns…'}</p>:<div className="rp-table rc-return-register"><table><thead><tr><th>Original receipt / product</th><th>Quantity</th><th>Refund UGX</th><th>Status</th><th>Action</th></tr></thead><tbody>{filteredRows.map(r=><tr key={r.id}><td data-label="Receipt / product"><strong>{r.receipt}</strong><small>{r.name}</small></td><td data-label="Quantity">{r.quantity}</td><td data-label="Refund UGX">{fmt(r.gross)}</td><td data-label="Status"><span className={'rp-status '+(r.status==='paid'?'is-good':r.status==='rejected'?'is-warn':'is-warn')}>{r.status==='pending'?'Pending review':r.status==='approved'?'Approved · unpaid':r.status==='paid'?'Paid':r.status}</span></td><td data-label="Action"><button type="button" disabled={busy} onClick={()=>{setDetailId(r.id);setError('')}}>Open return <ChevronRight size={15}/></button></td></tr>)}</tbody></table>{!filteredRows.length&&<p>No returns in this view.</p>}</div>}</section>
 {selectedReturn&&<FrontOfficeDialog title="Return details" subtitle={selectedReturn.receipt+' · '+selectedReturn.name} wide busy={busy||isOpen()} onClose={()=>{setDetailId('');setError('')}} footer={<button className="rp-outline" disabled={busy} onClick={()=>{setDetailId('');setError('')}}>Close</button>}>
 {error&&<p role="alert" className="rc-error">{error}</p>}{notice&&<p role="status" className="rp-success">{notice}</p>}
 {(()=>{const r=selectedReturn;return <article className="rc-return-detail"><div className="rc-summary"><span>Quantity</span><b>{r.quantity} units</b><span>Refund amount UGX</span><b>{fmt(r.gross)}</b><span>Tax reversal UGX</span><b>{fmt(r.tax)}</b><span>Status</span><b>{r.status}</b><span>Disposition</span><b>{r.disposition.replaceAll('_',' ')}</b></div><h3>Reason and evidence</h3><p>{r.reason}{r.review_note?' · Review: '+r.review_note:''}{r.payout_note?' · Payout: '+r.payout_note:''}</p>
 {manager&&r.status==='pending'&&<div className="rc-actions"><button disabled={busy||!data?.enabled} onClick={()=>decide(r,'approved')}>Approve</button><button disabled={busy} onClick={()=>decide(r,'rejected')}>Reject</button></div>}
 {manager&&r.status==='approved'&&r.till_overdue&&<button disabled={busy} onClick={()=>decide(r,'rejected')}>Cancel confirmed unpaid overdue return</button>}
 {!manager&&!inspector&&r.status==='approved'&&<button disabled={busy||!data?.enabled} onClick={()=>payout(r)}>Record confirmed cash payout</button>}
 {r.status==='paid'&&<p>Paid · GL {r.journal_status} · {r.stock_restored?'Stock restored':'Stock not restored'}</p>}{r.status==='paid'&&r.disposition==='received'&&<><p>{r.inspection?'Inspection: '+r.inspection.condition+' · '+r.inspection.status+' · '+r.inspection.evidence:'Awaiting physical inspection. Keep goods separate from saleable stock.'}</p>{r.inspection?.status==='restored'&&<p>Recovered cost UGX {fmt(r.inspection.recovered_cost)} · GL {r.inspection.journal_status}</p>}{inspector&&!r.inspection&&data?.inspection_enabled&&<button disabled={busy} onClick={()=>inspect(r)}>Record inspection</button>}{manager&&r.inspection?.status==='pending'&&<div className="rc-actions"><button disabled={busy||!data?.inspection_enabled} onClick={()=>reviewInspection(r,'approved')}>Approve inspection</button><button disabled={busy} onClick={()=>reviewInspection(r,'rejected')}>Reject inspection</button></div>}{inspector&&r.inspection?.status==='approved'&&r.inspection.condition==='resellable'&&data?.inspection_enabled&&<button disabled={busy} onClick={()=>restore(r)}>Restore inspected stock</button>}</>}</article>})()}</FrontOfficeDialog>}</section>
}
