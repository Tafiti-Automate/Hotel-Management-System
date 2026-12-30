import {useEffect,useRef,useState,type FormEvent} from 'react'
import {OperationalHeader} from '../components/OperationalWorkspace'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import {createBackendRecord,errorMessage,readBackendPayload} from '../lib/api'
import {ApiHttpError} from '../features/shared/httpError'
import {confirmAction} from '../lib/systemDialogs'

const base='hospitality-guest-services'
const handoverBase='hospitality-guest-service-handovers'
const categories={complaint:'Complaint',concierge:'Concierge',wake_up:'Wake-up call',luggage:'Luggage assistance',housekeeping:'Housekeeping',engineering:'Engineering',laundry:'Laundry',food_beverage:'Food & beverage',other:'Other request'}
const departments={front_office:'Front Office',housekeeping:'Housekeeping',engineering:'Engineering',laundry:'Laundry',food_beverage:'Food & beverage'}
const actions={claim:'Accept request',resolve:'Complete request',release:'Return to queue',escalate:'Escalate priority',cancel:'Cancel request',reassign:'Reassign department'}
const states={active:'Outstanding',open:'Open',in_progress:'In progress',overdue:'Overdue',urgent:'Urgent outstanding',resolved:'Resolved',cancelled:'Cancelled',all:'All records'}
const fixedDepartment:Record<string,string>={concierge:'front_office',wake_up:'front_office',luggage:'front_office',housekeeping:'housekeeping',engineering:'engineering',laundry:'laundry',food_beverage:'food_beverage'}
const label=(values:Record<string,string>,key:string)=>values[key]||key.replaceAll('_',' ')
const dateTime=(value:string|null)=>value?new Intl.DateTimeFormat('en-UG',{dateStyle:'medium',timeStyle:'short',timeZone:'Africa/Kampala'}).format(new Date(value)):'—'
type Event={action:string;status:string;department:string;revision:number;actor:string;note:string;occurred_at:string}
type Service={id:string;reference:string;category:string;department:string;priority:string;status:string;subject:string;instructions:string;room:string|null;guest?:string;reservation_reference?:string;stay_status:string;luggage_pieces:number|null;due_at:string;created_at:string;started_at:string|null;closed_at:string|null;created_by:string;assigned_to:string|null;resolution:string;overdue:boolean;revision:number;response_minutes:number|null;resolution_minutes:number|null;actions:string[];events?:Event[]}
type Page<T>={results:T[];page:number;pages:number;count?:number}
type Queue=Page<Service>&{counts:{open:number;in_progress:number;overdue:number;urgent:number};can_create:boolean;can_handover:boolean;can_review_handover:boolean;can_view_guest:boolean;departments:string[]}
type Stay={id:string;room:string;guest:string;reference:string}
type Snapshot={id:string;subject:string;department:string;status:string;priority:string;due_at:string;room:string|null;assigned_to:string|null;revision:number}
type Handover={id:string;prepared_at:string;prepared_by:string;note:string;outstanding:Snapshot[];acknowledged_at:string|null;acknowledged_by:string|null;can_acknowledge:boolean}
type Body=Record<string,string|number>
type Operation={path:string;body:Body}

function Pager({page,pages,onChange,busy}:{page:number;pages:number;onChange:(n:number)=>void;busy:boolean}){
 return <div className="axis-gs-pager"><span>Page {page} of {pages}</span><div className="hs-inline-actions"><button type="button" className="hs-button" disabled={busy||page<=1} onClick={()=>onChange(page-1)}>Previous</button><button type="button" className="hs-button" disabled={busy||page>=pages} onClick={()=>onChange(page+1)}>Next</button></div></div>
}
function Notice({message,kind='error'}:{message:string;kind?:'error'|'success'|'info'}){
 return message?<div className={'hs-notice hs-notice-'+kind} role={kind==='error'?'alert':'status'}>{message}</div>:null
}
function Status({row}:{row:Pick<Service,'status'|'overdue'|'priority'>}){
 return <span className={'axis-gs-status '+(row.overdue?'is-overdue':row.status==='resolved'?'is-complete':row.priority==='urgent'?'is-urgent':'')}>{row.overdue?'Overdue':label(states,row.status)}{row.priority==='urgent'&&!row.overdue?' · Urgent':''}</span>
}

/** Every ambiguous write can be retried with the exact same operation ID/body. */
function useWrite(onSaved:(operation:Operation)=>void){
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[pending,setPending]=useState<Operation|null>(null)
 const lock=useRef(false),mounted=useRef(true)
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[])
 const submit=async(operation:Operation)=>{
  if(lock.current)return
  lock.current=true;setBusy(true);setError('');setPending(operation)
  try{
   await createBackendRecord(operation.path,operation.body)
   if(mounted.current){setPending(null);onSaved(operation)}
  }catch(e){
   if(mounted.current){
    const rejected=e instanceof ApiHttpError&&[400,401,403,404,409,422].includes(e.status)
    if(rejected)setPending(null)
    setError(errorMessage(e)+(rejected?'':' The result is unconfirmed. Retry the exact saved operation or review the queue before creating another request.'))
   }
  }finally{lock.current=false;if(mounted.current)setBusy(false)}
 }
 const leave=async(onClose:()=>void)=>{
  if(busy)return
  if(pending&&!(await confirmAction('The previous operation is unconfirmed. Review the queue before submitting another request. Close this screen?')))return
  onClose()
 }
 return {busy,error,pending,submit,leave}
}
function Retry({write}:{write:ReturnType<typeof useWrite>}){
 return <><Notice message={write.error}/>{write.pending&&!write.busy&&<button className="hs-button" type="button" onClick={()=>void write.submit(write.pending!)}>Retry exact saved operation</button>}</>
}

export default function GuestServicesWorkspace(){
 const [queue,setQueue]=useState<Queue|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState(''),[success,setSuccess]=useState('')
 const [tab,setTab]=useState<'queue'|'handover'>('queue'),[status,setStatus]=useState('active'),[department,setDepartment]=useState(''),[query,setQuery]=useState(''),[search,setSearch]=useState(''),[page,setPage]=useState(1),[refresh,setRefresh]=useState(0)
 const [modal,setModal]=useState<'new'|'handover'|null>(null),[selected,setSelected]=useState('')
 const reload=()=>setRefresh(n=>n+1)
 useEffect(()=>{
  let active=true
  setLoading(true);setError('')
  const params=new URLSearchParams({status,page:String(page),q:search})
  if(department)params.set('department',department)
  readBackendPayload<Queue>(base+'?'+params.toString()).then(data=>{if(active){setQueue(data);setPage(data.page)}}).catch(e=>{if(active){setQueue(null);setError(errorMessage(e))}}).finally(()=>{if(active)setLoading(false)})
  return()=>{active=false}
 },[status,department,search,page,refresh])
 useEffect(()=>{
  if(tab!=='queue'||modal||selected)return
  const timer=setInterval(()=>{if(document.visibilityState==='visible')setRefresh(n=>n+1)},30000)
  return()=>clearInterval(timer)
 },[tab,modal,selected])
 const saved=(message:string)=>{setModal(null);setSelected('');setSuccess(message);reload()}
 return <div className="hs-workspace axis-gs">
  <OperationalHeader area="Guest Experience" title="Guest Services Centre" description="Coordinate service requests, follow up on deadlines and hand over outstanding tasks." icon="support_agent" actions={<div className="hs-inline-actions">{queue?.can_create&&<button className="hs-button hs-button-primary" type="button" onClick={()=>{setSuccess('');setModal('new')}}>+ New request</button>}<button className="hs-button" type="button" disabled={loading} onClick={reload}>Refresh</button></div>}/>
  <Notice message={error}/><Notice message={success} kind="success"/>
  {queue&&<div className="hs-stats axis-gs-metrics">
   {([{key:'open',name:'Awaiting acceptance',value:queue.counts.open},{key:'in_progress',name:'In progress',value:queue.counts.in_progress},{key:'overdue',name:'Overdue',value:queue.counts.overdue},{key:'urgent',name:'Urgent outstanding',value:queue.counts.urgent}]).map(metric=><button type="button" key={metric.name} className={'hs-metric axis-gs-metric'+(metric.key==='overdue'&&metric.value?' is-overdue':'')} onClick={()=>{setTab('queue');setStatus(metric.key);setPage(1);setDepartment('');setSearch('');setQuery('')}}><span>{metric.name}</span><strong>{metric.value}</strong></button>)}
  </div>}
  {queue?.can_review_handover&&<div className="axis-gs-tabs" role="group" aria-label="Guest services views"><button type="button" className="hs-button" aria-pressed={tab==='queue'} onClick={()=>setTab('queue')}>Service desk</button><button type="button" className="hs-button" aria-pressed={tab==='handover'} onClick={()=>setTab('handover')}>Shift handover</button></div>}
  {tab==='queue'&&<section className="hs-panel">
   <div className="hs-panel-head"><h2>Service request register</h2><small>{queue?.count??'—'} matching requests</small></div>
   <div className="hs-panel-body">
    <form className="axis-gs-filters" onSubmit={e=>{e.preventDefault();setSearch(query.trim());setPage(1);reload()}}>
     <label>Find request<input value={query} onChange={e=>setQuery(e.target.value)} maxLength={120} placeholder={queue?.can_view_guest?"Subject, room or guest":"Subject or room"}/></label>
     <label>Department<select value={department} onChange={e=>{setDepartment(e.target.value);setPage(1)}}><option value="">All permitted departments</option>{Object.entries(departments).filter(([k])=>queue?.departments.includes(k)).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>
     <label>Status<select value={status} onChange={e=>{setStatus(e.target.value);setPage(1)}}>{Object.entries(states).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>
     <button className="hs-button" type="submit" disabled={loading}>Search</button><button type="button" className="hs-button" onClick={()=>{setQuery('');setSearch('');setDepartment('');setStatus('active');setPage(1)}}>Clear</button>
    </form>
    {loading&&<p className="axis-gs-loading" role="status">Refreshing property requests…</p>}
    {queue&&<><div className="hs-table-wrap" tabIndex={0} role="region" aria-label="Guest service requests"><table className="hs-table axis-gs-table"><thead><tr><th>Request</th><th>Room / guest</th><th>Department</th><th>Due (EAT)</th><th>Assigned to</th><th>Status</th><th>Action</th></tr></thead><tbody>{queue.results.map(row=><tr key={row.id}>
     <td><strong>{row.subject}</strong><small>{label(categories,row.category)}</small></td><td><strong>{row.room?'Room '+row.room:'No current room'}</strong>{row.guest&&<small>{row.guest}</small>}{row.stay_status!=='checked_in'&&<small>{row.stay_status.replaceAll('_',' ')}</small>}</td>
     <td>{label(departments,row.department)}</td><td>{dateTime(row.due_at)}</td><td>{row.assigned_to||'Unassigned'}</td><td><Status row={row}/></td><td><button type="button" className="hs-button" disabled={loading} onClick={()=>{setSuccess('');setSelected(row.id)}}>Review</button></td>
    </tr>)}</tbody></table>{!queue.results.length&&!loading&&<div className="hs-empty">No service requests match this view.{queue.can_create&&status==='active'?' Record a guest request when assistance is needed.':''}</div>}</div><Pager page={queue.page} pages={queue.pages} onChange={setPage} busy={loading}/></>}
    {!queue&&!loading&&!error&&<div className="hs-empty">No verified requests are available.</div>}
   </div>
   <div className="axis-gs-foot">Deadlines use East Africa Time. The visible queue refreshes every 30 seconds; staff must make wake-up calls and carry out requested services.</div>
  </section>}
  {tab==='handover'&&queue?.can_review_handover&&<HandoverRegister revision={refresh} canCreate={queue.can_handover} onPrepare={()=>setModal('handover')} onSaved={()=>{setSuccess('Handover acknowledged.');reload()}}/>}
  {modal==='new'&&<NewRequest onClose={()=>setModal(null)} onSaved={()=>saved('Service request recorded and assigned to the department.')}/>}
  {selected&&<RequestDetail id={selected} onClose={()=>setSelected('')} onSaved={()=>saved('Service request updated.')}/>}
  {modal==='handover'&&<PrepareHandover onClose={()=>setModal(null)} onSaved={()=>saved('Shift handover recorded. Another Front Office employee must acknowledge it.')}/>}
 </div>
}

function NewRequest({onClose,onSaved}:{onClose:()=>void;onSaved:()=>void}){
 const [stays,setStays]=useState<Page<Stay>|null>(null),[stay,setStay]=useState<Stay|null>(null),[query,setQuery]=useState(''),[search,setSearch]=useState(''),[page,setPage]=useState(1),[loading,setLoading]=useState(true),[loadError,setLoadError]=useState('')
 const [category,setCategory]=useState('other'),[department,setDepartment]=useState('front_office'),[priority,setPriority]=useState('normal'),[subject,setSubject]=useState(''),[instructions,setInstructions]=useState(''),[deadline,setDeadline]=useState(''),[pieces,setPieces]=useState('')
 const write=useWrite(onSaved)
 useEffect(()=>{
  let active=true;setLoading(true);setLoadError('')
  readBackendPayload<Page<Stay>>(base+'/stays?q='+encodeURIComponent(search)+'&page='+page).then(v=>{if(active)setStays(v)}).catch(e=>{if(active){setStays(null);setLoadError(errorMessage(e))}}).finally(()=>{if(active)setLoading(false)})
  return()=>{active=false}
 },[search,page])
 const submit=(e:FormEvent)=>{e.preventDefault();if(!stay||write.pending)return
  const body:Body={operation_id:crypto.randomUUID(),reservation:stay.id,category,department,priority,subject:subject.trim(),instructions:instructions.trim()}
  if(deadline)body.due_at=deadline+':00+03:00'
  if(category==='luggage')body.luggage_pieces=Number(pieces)
  void write.submit({path:base,body})
 }
 const disabled=write.busy||!!write.pending
 return <FrontOfficeDialog title="New guest service request" subtitle="Select the currently checked-in guest and the department responsible." busy={write.busy} wide onClose={()=>void write.leave(onClose)}>
  <div className="axis-gs-dialog-stack"><Retry write={write}/>
   <section className="axis-gs-box"><h3>Guest stay</h3>
    {stay?<div className="axis-gs-stay"><div><strong>Room {stay.room} · {stay.guest}</strong><small>{stay.reference}</small></div><button type="button" className="hs-button" disabled={disabled} onClick={()=>setStay(null)}>Change</button></div>:<>
    <form className="axis-gs-search" onSubmit={e=>{e.preventDefault();setSearch(query.trim());setPage(1)}}><label>Find in-house guest<input maxLength={120} value={query} onChange={e=>setQuery(e.target.value)} placeholder="Room, guest or reservation" data-dialog-initial-focus/></label><button className="hs-button" disabled={loading||disabled} type="submit">Search</button></form>
    <Notice message={loadError}/>{loading&&<p role="status">Loading checked-in guests…</p>}
    {stays&&<><div className="axis-gs-stay-list">{stays.results.map(row=><button type="button" disabled={loading||disabled} className="axis-gs-stay" key={row.id} onClick={()=>setStay(row)}><span><strong>Room {row.room} · {row.guest}</strong><small>{row.reference}</small></span><span>Select</span></button>)}{!stays.results.length&&!loading&&<div className="hs-empty">No checked-in guest matches. Complete check-in first if the guest has arrived.</div>}</div><Pager page={stays.page} pages={stays.pages} onChange={setPage} busy={loading||disabled}/></>}
    </>}
   </section>
   <form onSubmit={submit} className="axis-gs-dialog-stack">
    <fieldset disabled={disabled} className="axis-gs-form-grid">
     <label>Service type<select value={category} onChange={e=>{const v=e.target.value;setCategory(v);setDepartment(fixedDepartment[v]||'front_office')}}>{Object.entries(categories).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
     <label>Assign department<select disabled={!!fixedDepartment[category]||disabled} value={department} onChange={e=>setDepartment(e.target.value)}>{Object.entries(departments).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
     <label>Priority<select value={priority} onChange={e=>setPriority(e.target.value)}><option value="normal">Normal</option><option value="urgent">Urgent</option></select></label>
     <label>{category==='wake_up'?'Requested wake-up time (EAT)':'Deadline (EAT, optional)'}<input type="datetime-local" required={category==='wake_up'} value={deadline} onChange={e=>setDeadline(e.target.value)}/></label>
     {category==='luggage'&&<label>Number of luggage pieces<input type="number" min="1" max="100" required value={pieces} onChange={e=>setPieces(e.target.value)}/></label>}
     <label className="axis-gs-wide">Request summary<input required maxLength={120} value={subject} onChange={e=>setSubject(e.target.value)} placeholder="e.g. Extra towels requested"/></label>
     <label className="axis-gs-wide">Service instructions (optional)<textarea maxLength={500} rows={3} value={instructions} onChange={e=>setInstructions(e.target.value)} placeholder="Instructions the assigned department needs to complete the request"/></label>
    </fieldset>
    <small>{category==='wake_up'?'Staff must make and confirm the wake-up call manually.':category==='luggage'?'Records assistance and piece count, not a secured baggage custody record.':'If no deadline is set, normal requests target 60 minutes and urgent requests 15 minutes.'} Do not enter identity numbers, payment details or private guest information.</small>
    <div className="hs-inline-actions axis-gs-end"><button type="button" className="hs-button" onClick={()=>void write.leave(onClose)} disabled={write.busy}>Cancel</button><button type="submit" className="hs-button hs-button-primary" disabled={!stay||!subject.trim()||disabled}>{write.busy?'Saving…':'Record request'}</button></div>
   </form>
  </div>
 </FrontOfficeDialog>
}

function RequestDetail({id,onClose,onSaved}:{id:string;onClose:()=>void;onSaved:()=>void}){
 const [record,setRecord]=useState<Service|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true),[reload,setReload]=useState(0)
 const [action,setAction]=useState(''),[note,setNote]=useState(''),[department,setDepartment]=useState('')
 const write=useWrite(onSaved)
 useEffect(()=>{
  let active=true;setLoading(true);setError('');setAction('')
  readBackendPayload<Service>(base+'/'+id).then(r=>{if(active)setRecord(r)}).catch(e=>{if(active){setRecord(null);setError(errorMessage(e))}}).finally(()=>{if(active)setLoading(false)})
  return()=>{active=false}
 },[id,reload])
 const submit=(e:FormEvent)=>{e.preventDefault();if(!record||!action||write.pending)return
  const body:Body={operation_id:crypto.randomUUID(),action,expected_revision:record.revision,note:note.trim()}
  if(action==='reassign')body.department=department
  void write.submit({path:base+'/'+id,body})
 }
 return <FrontOfficeDialog title="Service request" subtitle={record?.subject} busy={write.busy} wide onClose={()=>void write.leave(onClose)}>
  <div className="axis-gs-dialog-stack"><Retry write={write}/><Notice message={error}/>{loading&&<p role="status">Loading request…</p>}{record&&!loading&&<>
   <div className="axis-gs-stay"><div><strong>{record.subject}</strong><small>{label(categories,record.category)} · {label(departments,record.department)}</small></div><Status row={record}/></div>
   <dl className="axis-gs-details">{Object.entries({'Room':record.room||'No current room',...(record.guest?{'Guest':record.guest,'Reservation':record.reservation_reference}:{}),'Due (EAT)':dateTime(record.due_at),'Opened':dateTime(record.created_at),'Recorded by':record.created_by,'Assigned to':record.assigned_to||'Unassigned','First accepted':dateTime(record.started_at),'Response time':record.response_minutes===null?'—':record.response_minutes+' min','Closed':dateTime(record.closed_at),'Resolution time':record.resolution_minutes===null?'—':record.resolution_minutes+' min',...(record.luggage_pieces!==null?{'Luggage pieces':String(record.luggage_pieces)}:{})}).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
   {record.stay_status!=='checked_in'&&<Notice kind="info" message="The original guest is no longer checked in. Do not deliver to the room without verifying the guest's whereabouts."/>}
   {record.instructions&&<div className="axis-gs-box"><h3>Instructions</h3><p>{record.instructions}</p></div>}
   {record.resolution&&<div className="axis-gs-box"><h3>Outcome</h3><p>{record.resolution}</p></div>}
   {record.actions.length>0&&<form className="axis-gs-dialog-stack" onSubmit={submit}>
    <fieldset disabled={write.busy||!!write.pending} className="axis-gs-form-grid"><label className="axis-gs-wide">Next action<select value={action} required onChange={e=>{setAction(e.target.value);setNote('');setDepartment('')}}><option value="">Choose an action</option>{record.actions.map(k=><option value={k} key={k}>{label(actions,k)}</option>)}</select></label>
     {action==='reassign'&&<label className="axis-gs-wide">New department<select value={department} required onChange={e=>setDepartment(e.target.value)}><option value="">Select department</option>{Object.entries(departments).filter(([k])=>k!==record.department).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>}
     {action&&<label className="axis-gs-wide">{action==='resolve'?'Actual service outcome / guest response':action==='claim'?'Acceptance note (optional)':'Reason'}<textarea rows={3} maxLength={500} value={note} required={action!=='claim'} onChange={e=>setNote(e.target.value)}/></label>}
    </fieldset>
    {action==='resolve'&&record.category==='wake_up'&&<Notice kind="info" message="Record the actual call outcome, including whether the guest answered. This does not dial the room."/>}
    {action==='resolve'&&record.category==='complaint'&&<Notice kind="info" message="Document what was done and any guest response. Do not claim the guest accepted the resolution unless confirmed."/>}
    <div className="hs-inline-actions axis-gs-end"><button type="button" className="hs-button" disabled={write.busy||!!write.pending} onClick={()=>setReload(n=>n+1)}>Refresh request</button><button type="submit" className="hs-button hs-button-primary" disabled={!action||write.busy||!!write.pending||(action!=='claim'&&!note.trim())||(action==='reassign'&&!department)}>{write.busy?'Saving…':action?label(actions,action):'Apply action'}</button></div>
   </form>}
   <section className="axis-gs-box"><h3>Service history</h3><ol className="axis-gs-history">{record.events?.map(ev=><li key={ev.revision}><strong>{ev.action==='created'?'Request recorded':label(actions,ev.action)}</strong><small>{dateTime(ev.occurred_at)} · {ev.actor} · {label(departments,ev.department)}</small>{ev.note&&<p>{ev.note}</p>}</li>)}</ol></section>
  </>}</div>
 </FrontOfficeDialog>
}

function HandoverRegister({revision,canCreate,onPrepare,onSaved}:{revision:number;canCreate:boolean;onPrepare:()=>void;onSaved:()=>void}){
 const [data,setData]=useState<Page<Handover>|null>(null),[page,setPage]=useState(1),[error,setError]=useState(''),[loading,setLoading]=useState(true),[selection,setSelection]=useState<Handover|null>(null)
 useEffect(()=>{
  let active=true;setLoading(true);setError('')
  readBackendPayload<Page<Handover>>(handoverBase+'?page='+page).then(v=>{if(active)setData(v)}).catch(e=>{if(active){setData(null);setError(errorMessage(e))}}).finally(()=>{if(active)setLoading(false)})
  return()=>{active=false}
 },[page,revision])
 return <section className="hs-panel"><div className="hs-panel-head"><h2>Guest service shift handovers</h2>{canCreate&&<button className="hs-button hs-button-primary" type="button" disabled={loading} onClick={onPrepare}>Prepare handover</button>}</div><div className="hs-panel-body axis-gs-dialog-stack">
  <p className="axis-gs-muted">Each handover records all outstanding service requests at the time it was prepared. Another Front Office employee acknowledges receipt; this does not resolve the individual requests or close the business date.</p>
  <Notice message={error}/>{loading&&<p role="status">Loading shift handovers…</p>}
  {data&&<><div className="hs-table-wrap" tabIndex={0} role="region" aria-label="Guest service handovers"><table className="hs-table axis-gs-table"><thead><tr><th>Prepared (EAT)</th><th>Prepared by</th><th>Outstanding</th><th>Acknowledgement</th><th>Action</th></tr></thead><tbody>{data.results.map(row=><tr key={row.id}><td>{dateTime(row.prepared_at)}</td><td>{row.prepared_by}</td><td>{row.outstanding.length}</td><td>{row.acknowledged_at?<>{row.acknowledged_by}<small>{dateTime(row.acknowledged_at)}</small></>:'Awaiting acknowledgement'}</td><td><button type="button" className="hs-button" onClick={()=>setSelection(row)}>Review handover</button></td></tr>)}</tbody></table>{!data.results.length&&!loading&&<div className="hs-empty">No shift handovers have been recorded.</div>}</div><Pager page={data.page} pages={data.pages} onChange={setPage} busy={loading}/></>}
 </div>{selection&&<HandoverReview selection={selection} key={selection.id} onClose={()=>setSelection(null)} onSaved={()=>{setSelection(null);onSaved()}}/>}</section>
}

function HandoverReview({selection,onClose,onSaved}:{selection:Handover;onClose:()=>void;onSaved:()=>void}){
 const write=useWrite(onSaved)
 return <FrontOfficeDialog title="Review shift handover" subtitle={dateTime(selection.prepared_at)+' · '+selection.prepared_by} wide busy={write.busy} onClose={()=>void write.leave(onClose)}>
  <div className="axis-gs-dialog-stack"><Retry write={write}/>{selection.note&&<div className="axis-gs-box"><h3>Handover note</h3><p>{selection.note}</p></div>}
  <h3>{selection.outstanding.length} outstanding requests at handover</h3>
  <div className="hs-table-wrap" role="region" tabIndex={0} aria-label="Outstanding requests snapshot"><table className="hs-table axis-gs-table"><thead><tr><th>Request</th><th>Room</th><th>Department</th><th>Deadline (EAT)</th><th>Status / assignee</th></tr></thead><tbody>{selection.outstanding.map(row=><tr key={row.id}><td><strong>{row.subject}</strong>{row.priority==='urgent'&&<small>Urgent</small>}</td><td>{row.room||'—'}</td><td>{label(departments,row.department)}</td><td>{dateTime(row.due_at)}</td><td>{label(states,row.status)}<small>{row.assigned_to||'Unassigned'}</small></td></tr>)}</tbody></table>{!selection.outstanding.length&&<p className="hs-empty">No outstanding requests at the recorded time.</p>}</div>
  <Notice kind="info" message="This is the saved snapshot. Open the service desk for current statuses."/>
  {selection.can_acknowledge&&<button className="hs-button hs-button-primary" type="button" disabled={write.busy||!!write.pending} onClick={()=>void write.submit({path:handoverBase+'/'+selection.id+'/acknowledge',body:{}})}>Acknowledge handover</button>}
  {selection.acknowledged_at&&<Notice kind="success" message={'Acknowledged by '+selection.acknowledged_by+' · '+dateTime(selection.acknowledged_at)}/>}
  </div></FrontOfficeDialog>
}

function PrepareHandover({onClose,onSaved}:{onClose:()=>void;onSaved:()=>void}){
 const [note,setNote]=useState('')
 const write=useWrite(onSaved)
 const submit=(e:FormEvent)=>{e.preventDefault();if(!write.pending)void write.submit({path:handoverBase,body:{operation_id:crypto.randomUUID(),note:note.trim()}})}
 return <FrontOfficeDialog title="Prepare shift handover" subtitle="Save the current outstanding service requests for the incoming shift." busy={write.busy} onClose={()=>void write.leave(onClose)}>
  <form onSubmit={submit} className="axis-gs-dialog-stack"><Retry write={write}/><label>Handover notes (optional)<textarea rows={4} maxLength={500} value={note} disabled={write.busy||!!write.pending} onChange={e=>setNote(e.target.value)} placeholder="Important matters for the incoming staff" data-dialog-initial-focus/></label><Notice kind="info" message="Another assigned Front Office employee must acknowledge this handover before the next one can be prepared."/><div className="hs-inline-actions axis-gs-end"><button type="button" className="hs-button" disabled={write.busy} onClick={()=>void write.leave(onClose)}>Cancel</button><button type="submit" className="hs-button hs-button-primary" disabled={write.busy||!!write.pending}>{write.busy?'Saving…':'Record handover'}</button></div></form>
 </FrontOfficeDialog>
}
