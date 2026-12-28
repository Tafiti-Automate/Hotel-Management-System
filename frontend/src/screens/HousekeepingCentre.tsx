import { OperationalHeader, OperationalMetricGrid, OperationalStatus } from '../components/OperationalWorkspace'
import ConfirmTransaction from '../components/ConfirmTransaction'
import {useEffect,useRef,useState} from 'react'
import {getSessionGeneration} from '../lib/api'
import {workspaceScope} from '../features/shared/registerContinuity'
import RegisterPager from '../components/RegisterPager'
import {registerPage} from '../features/shared/transactionWorkspace'

import {createBackendRecord,readBackendPayload,errorMessage} from '../lib/api'
import {useApp} from '../state/AppContext'
import {roleKey} from '../lib/access'
const root='hospitality-housekeeping'
type Room={id:string;number:string;floor:string;status:string;condition:string;active_task:boolean;maintenance_hold:boolean;ready:boolean}
type Staff={id:string;name:string}
type Event={actor:string;action:string;note:string;at:string;checklist?:Record<string,boolean>}
type Task={id:string;room:string;number:string;floor:string;kind:string;priority:string;status:string;assigned_to:string;assignee:string;created_at:string;started_at:string|null;completed_at:string|null;inspected_at:string|null;rework_count:number;history:Event[]}
type Payload={rooms:Room[];tasks:Task[];task_count:number;counts:Record<string,number>;staff:Staff[];productivity:(Staff&{active:number;inspected_30d:number;rework_30d:number})[];checklist:string[]}
const pretty=(v:string)=>v.replace(/_/g,' ').replace(/^./,x=>x.toUpperCase())
const checkpoints:Record<string,string>={bed_linen:'Bed and linen checked',bathroom:'Bathroom cleaned and sanitized',surfaces_floors:'Surfaces and floors checked',amenities:'Amenities replenished as required',waste_removed:'Waste removed'}
const states=['unassigned','assigned','in_progress','awaiting_inspection','inspected','cancelled']
export default function HousekeepingCentre(){
 const app=useApp()
 return <ScopedHousekeeping key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'housekeeping')}/>
}
function ScopedHousekeeping(){
 const app=useApp(),role=roleKey(app.user),supervisor=role==='housekeeping supervisor',worker=role==='housekeeper'
 const [data,setData]=useState<Payload|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [search,setSearch]=useState(''),[filter,setFilter]=useState('active'),[room,setRoom]=useState(''),[priority,setPriority]=useState('normal'),[queueNote,setQueueNote]=useState('')
 const [taskId,setTaskId]=useState(''),[assignee,setAssignee]=useState(''),[taskPriority,setTaskPriority]=useState('normal'),[note,setNote]=useState(''),[checks,setChecks]=useState<Record<string,boolean>>({})
 const selected=data?.tasks.find(t=>t.id===taskId)
 const tasks=data?.tasks.filter(t=>(filter==='all'||(filter==='active'?!['inspected','cancelled'].includes(t.status):t.status===filter))&&[t.number,t.floor,t.assignee,t.kind,t.priority].join(' ').toLowerCase().includes(search.trim().toLowerCase()))||[]
 const [page,setPage]=useState(1),[readFailed,setReadFailed]=useState(false)
 const lock=useRef(false)
 const detailsRef=useRef<HTMLDivElement>(null)
 const revealDetails=()=>requestAnimationFrame(()=>{detailsRef.current?.scrollIntoView({block:"nearest"});detailsRef.current?.focus({preventScroll:true})})
 const view=registerPage(tasks,page,25)
 useEffect(()=>setPage(1),[search,filter])
 async function load(){try{setData(await readBackendPayload<Payload>(root));setReadFailed(false)}catch(e){setReadFailed(true);throw e}}
 async function task(fn:()=>Promise<void>){if(lock.current)return;lock.current=true;setBusy(true);setError('');setNotice('');try{await fn()}catch(e){setError(errorMessage(e))}finally{lock.current=false;setBusy(false)}}
 useEffect(()=>{void task(load)},[])
 const select=(t:Task)=>{setTaskId(t.id);setAssignee(t.assigned_to);setTaskPriority(t.priority);setNote('');setChecks({});revealDetails()}
 const action=(op:string)=>void task(async()=>{if(readFailed||!selected||note.trim().length<8)return
   await createBackendRecord(root,{action:op,task:selected.id,note,priority:taskPriority,...(op==='assign'?{employee:assignee}:{}),...(op==='inspect'?{checklist:checks}:{})})
   setNote('');setChecks({});setNotice(op==='inspect'?'Inspection passed; room marked inspected.':op==='rework'?'Room returned for re-cleaning.':'Task updated.');try{await load()}catch(e){throw new Error('Task updated, but refresh failed. Refresh before continuing. '+errorMessage(e))}
 })
 const queue=()=>void task(async()=>{if(readFailed||!room||queueNote.trim().length<8)return
   await createBackendRecord(root,{action:'queue',room,priority,note:queueNote});setRoom('');setQueueNote('');setNotice('Cleaning task queued. Room is marked dirty until inspection passes.');try{await load()}catch(e){throw new Error('Task queued, but refresh failed. Refresh before continuing. '+errorMessage(e))}
 })
 const completeChecklist=!!data?.checklist.length&&data.checklist.every(k=>checks[k]===true)
 return <section className="enterprise-workspace axis-service-workspace">
 <OperationalHeader area="Hotel operations / Housekeeping" title={worker?'My Cleaning Assignments':'Housekeeping Management'} icon="cleaning_services" description="Room readiness, cleaning assignments and independent inspection." actions={<button type="button" className="hs-button" disabled={busy} onClick={()=>void task(load)}>{busy?'Refreshing…':'Refresh'}</button>}/>
 {error&&<p role="alert" className="fr-error">{error}</p>}{notice&&<p role="status">{notice}</p>}
 {!data&&busy&&<div className="axis-hr-skeleton" role="status" aria-label="Loading housekeeping records">{Array.from({length:5},(_,i)=><span key={i}/>)}</div>}
 {readFailed&&<p className="hs-notice hs-notice-info">Records could not be refreshed. Refresh before taking another action.</p>}
 {data&&!readFailed&&<>
 <OperationalMetricGrid label={worker?'My workload':'Operational overview'} metrics={[
  ...(!worker?[{label:'Unassigned',value:data.counts.unassigned,tone:'attention' as const,hint:'Needs assignment'}]:[]),
  {label:'Assigned',value:data.counts.assigned,hint:'Ready to start'},
  {label:'In progress',value:data.counts.in_progress,tone:'attention',hint:'Cleaning underway'},
  {label:'Awaiting inspection',value:data.counts.awaiting_inspection,tone:'attention',hint:'Independent review'},
  {label:'Inspected · last 30 days',value:data.counts.inspected_30d,tone:'good',hint:'Recorded completed inspection'},
 ]}/>
 {!worker&&<section className="hs-panel" style={{marginBottom:16}}><header className="hs-panel-head"><h2>Room readiness board</h2></header><div className="hs-panel-body"><p>Occupancy remains controlled by Front Office. A room with an active cleaning task cannot be checked in or used for an occupied-room move.</p><div className="axis-room-readiness-grid">{data.rooms.map(r=><article key={r.id} className="axis-room-readiness" data-ready={r.ready?'yes':'no'}><div><strong>Room {r.number}</strong><small>{r.floor?'Floor '+r.floor:''}</small></div><OperationalStatus value={r.ready?'ready':r.status==='occupied'?'occupied':r.status==='out_of_order'?'out_of_order':'pending'} label={r.ready?'Ready for check-in':r.status==='occupied'?'In house':r.status==='out_of_order'?'Out of service':'Not ready'}/><p>{pretty(r.condition)}{r.active_task?' · Cleaning task active':''}{r.maintenance_hold?' · Critical maintenance hold':''}</p></article>)}</div></div></section>}
 {supervisor&&<section className="hs-panel" style={{marginBottom:16}}><header className="hs-panel-head"><h2>Queue a cleaning task</h2></header><div className="hs-panel-body"><form onSubmit={e=>{e.preventDefault();queue()}}><fieldset disabled={busy} className="axis-operational-fields" style={{border:0,padding:0,margin:0}}><label>Room<select value={room} required onChange={e=>setRoom(e.target.value)}><option value="">Select room</option>{data.rooms.filter(r=>!r.active_task&&r.status!=='out_of_order').map(r=><option key={r.id} value={r.id}>{r.number} · {pretty(r.status)} · {pretty(r.condition)}</option>)}</select></label><label>Priority<select value={priority} onChange={e=>setPriority(e.target.value)}><option value="normal">Normal</option><option value="urgent">Urgent</option></select></label><label>Cleaning instructions<textarea value={queueNote} onChange={e=>setQueueNote(e.target.value)} required minLength={8} maxLength={250}/></label><button className="hs-button hs-button-primary" disabled={busy||!room||queueNote.trim().length<8} type="submit">Queue task</button></fieldset></form><p>Checkout and occupied-room moves automatically queue turnover cleaning. Occupied rooms can be queued for stayover service.</p></div></section>}
 <section className="hs-panel" style={{marginBottom:16}}><header className="hs-panel-head"><h2>{worker?'My assigned tasks':'Cleaning task register'}</h2></header><div className="hs-panel-body"><div className="axis-operational-filters"><label>Search<input value={search} placeholder="Room, floor, employee" onChange={e=>setSearch(e.target.value)}/></label><label>Status<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="active">Active tasks</option><option value="all">All displayed tasks</option>{states.map(s=><option key={s} value={s}>{pretty(s)}</option>)}</select></label></div>
 <p>Showing {tasks.length} matching tasks from up to 500 active or recently updated records. Total eligible: {data.task_count}.</p><div className="hs-table-wrap" role="region" aria-label="Cleaning task register table" tabIndex={0}><table className="hs-table"><thead><tr><th>Room</th><th>Service</th><th>Priority</th><th>Assignee</th><th>Status</th><th>Rework</th><th>Details</th></tr></thead><tbody>{view.rows.map(t=><tr key={t.id}><td>{t.number}</td><td>{pretty(t.kind)}</td><td><OperationalStatus value={t.priority}/></td><td>{t.assignee||'Unassigned'}</td><td><OperationalStatus value={t.status}/></td><td>{t.rework_count}</td><td><button type="button" className="hs-button" disabled={busy} aria-pressed={taskId===t.id} onClick={()=>select(t)}>Open task</button></td></tr>)}</tbody></table>{!tasks.length&&<p>No matching cleaning tasks.</p>}</div><RegisterPager window={view} onPage={setPage} disabled={busy}/>
 {selected&&<div className="axis-task-details axis-operational-detail" ref={detailsRef} tabIndex={-1} role="region" aria-label="Selected cleaning task"><h3>Room {selected.number} · {pretty(selected.kind)} · {pretty(selected.status)}</h3><p>Assigned to: {selected.assignee||'Unassigned'}. Queued {new Date(selected.created_at).toLocaleString('en-UG')}.</p>
 {selected.started_at&&<p>Started: {new Date(selected.started_at).toLocaleString('en-UG')}</p>}{selected.completed_at&&<p>Cleaning completed: {new Date(selected.completed_at).toLocaleString('en-UG')}</p>}{selected.inspected_at&&<p>Inspected: {new Date(selected.inspected_at).toLocaleString('en-UG')}</p>}
 {((supervisor&&['unassigned','assigned','in_progress','awaiting_inspection'].includes(selected.status))||(worker&&['assigned','in_progress'].includes(selected.status)))&&<label>Action note<textarea value={note} onChange={e=>setNote(e.target.value)} minLength={8} maxLength={250}/></label>}
 {supervisor&&['unassigned','assigned','in_progress'].includes(selected.status)&&<div className="axis-operational-fields"><label>Housekeeper<select value={assignee} onChange={e=>setAssignee(e.target.value)}><option value="">Select housekeeper</option>{data.staff.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label><label>Priority<select value={taskPriority} onChange={e=>setTaskPriority(e.target.value)}><option value="normal">Normal</option><option value="urgent">Urgent</option></select></label><button className="hs-button hs-button-primary" disabled={busy||!assignee||note.trim().length<8} onClick={()=>action('assign')}>Assign / reassign</button></div>}
 {worker&&selected.status==='assigned'&&<button className="hs-button hs-button-primary" disabled={busy||note.trim().length<8} onClick={()=>action('start')}>Start cleaning</button>}
 {worker&&selected.status==='in_progress'&&<button className="hs-button hs-button-primary" disabled={busy||note.trim().length<8} onClick={()=>action('complete')}>Complete cleaning for inspection</button>}
 {supervisor&&selected.status==='awaiting_inspection'&&<><h4>Physical inspection checklist</h4><div className="axis-operational-checklist">{data.checklist.map(k=><label key={k}><input type="checkbox" checked={!!checks[k]} onChange={e=>setChecks(old=>({...old,[k]:e.target.checked}))}/> {checkpoints[k]||pretty(k)}</label>)}</div><div style={{display:'flex',gap:8,flexWrap:'wrap'}}><ConfirmTransaction title="Confirm physical inspection?" description="Confirm all physical checkpoints passed. This releases the cleaned room for normal Front Office readiness." confirmLabel="Pass inspection" className="hs-button hs-button-primary" busy={busy} disabled={!completeChecklist||note.trim().length<8} onConfirm={()=>action('inspect')}>Pass inspection</ConfirmTransaction><button className="hs-button" disabled={busy||note.trim().length<8} onClick={()=>action('rework')}>Return for re-cleaning</button></div></>}
 <details><summary>Task history</summary>{selected.history.map((h,i)=><div key={i}><strong>{pretty(h.action)}</strong> · {new Date(h.at).toLocaleString('en-UG')}<p>{h.note}</p>{h.checklist&&<p>All {Object.keys(h.checklist).length} inspection checkpoints passed.</p>}</div>)}</details><button className="hs-button" onClick={()=>setTaskId('')}>Close details</button></div>}
 </div></section>
 {supervisor&&<section className="hs-panel"><header className="hs-panel-head"><h2>Housekeeper workload and productivity</h2></header><div className="hs-panel-body"><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Housekeeper</th><th>Active assignments</th><th>Inspected tasks · 30 days</th><th>Rework count on recently updated tasks</th></tr></thead><tbody>{data.productivity.map(p=><tr key={p.id}><td>{p.name}</td><td>{p.active}</td><td>{p.inspected_30d}</td><td>{p.rework_30d}</td></tr>)}</tbody></table></div><p>Counts are attributed to the current or final assignee; not a payroll or timekeeping measure. Request housekeeping supplies through the existing authorized store requisition workflow.</p></div></section>}
 </>}
 <p className="hs-notice hs-notice-info">Cleaning tasks do not automatically issue stock or post costs. Manual room condition changes are available only when there is no active cleaning task.</p>
 </section>
}
