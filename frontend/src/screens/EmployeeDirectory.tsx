import {confirmAction} from '../lib/systemDialogs'
import { OperationalHeader } from '../components/OperationalWorkspace'
import { useEffect,useRef,useState } from 'react'
import {getSessionGeneration} from '../lib/api'
import {workspaceScope} from '../features/shared/registerContinuity'

import { useApp } from '../state/AppContext'
import { Avatar } from '../components/Avatar'
import { Icon } from '../components/Icon'
import { readBackendPayload,errorMessage,createBackendRecord } from '../lib/api'
import type { Row } from '../lib/data'
const str=(v:unknown)=>String(v??'')
const emptyFilters={search:'',property:'',department:'',employment:'all',access:'all'}
const accessTone=(v:unknown)=>v==='enabled'?'good':['requested','approved','password_setup_pending','temporary_password_expired','configuration_required'].includes(str(v))?'attention':'muted'
const date=(v:unknown)=>v?str(v).slice(0,10):'—'
export default function EmployeeDirectory(){
 const app=useApp()
 return <ScopedEmployeeDirectory key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'employees')}/>
}
function ScopedEmployeeDirectory(){
 const app=useApp()
 const canAdd=app.user.isSuperuser||app.user.permissions.includes('employees.add_employee')
 const canEdit=app.user.isSuperuser||app.user.permissions.includes('employees.change_employee')
 const it=app.user.isSuperuser||app.user.role.toLowerCase()==='system administrator'
 const [draft,setDraft]=useState(emptyFilters)
 const [filters,setFilters]=useState(emptyFilters)
 const [page,setPage]=useState(1)
 const [revision,setRevision]=useState(0)
 const [data,setData]=useState<Record<string,Row[]>>({})
 const [profile,setProfile]=useState<Record<string,Row[]>|null>(null)
 const [selected,setSelected]=useState('')
 const [tab,setTab]=useState<'overview'|'access'|'employment'>('overview')
 const [busy,setBusy]=useState(true)
 const [detailBusy,setDetailBusy]=useState(false)
 const [error,setError]=useState('')
 const [profileError,setProfileError]=useState('')
 const [transitionOptions,setTransitionOptions]=useState<Record<string,Row[]>|null>(null)
 const [transitionBusy,setTransitionBusy]=useState(false)
 const transitionLock=useRef(false)
 const profileRef=useRef<HTMLElement>(null)
 const profileTrigger=useRef<HTMLElement|null>(null)
 const closeProfile=()=>{if(transitionLock.current||app.formSaving)return;setSelected('');requestAnimationFrame(()=>profileTrigger.current?.focus({preventScroll:true}))}
 useEffect(()=>{if(selected)profileRef.current?.focus()},[selected])
 const [transitionError,setTransitionError]=useState('')
 const [change,setChange]=useState({action:'',reason:'',property:'',department:'',designation_record:'',designation:''})
 useEffect(()=>{
  if(app.formSaving)return
  let active=true
  setBusy(true);setError('')
  const query=new URLSearchParams({...filters,page:String(page)})
  for(const [key,value] of Object.entries(filters))if(!value)query.delete(key)
  void readBackendPayload('employees/directory?'+query.toString()).then(result=>{if(active)setData(result)}).catch(e=>{if(active){setData({});setError(errorMessage(e))}}).finally(()=>{if(active)setBusy(false)})
  return()=>{active=false}
 },[filters,page,revision,app.formSaving])
 useEffect(()=>{
  setProfile(null);setProfileError('')
  if(!selected||app.formSaving)return
  let active=true;setDetailBusy(true)
  void readBackendPayload('employees/'+encodeURIComponent(selected)+'/profile').then(result=>{if(active)setProfile(result)}).catch(e=>{if(active)setProfileError(errorMessage(e))}).finally(()=>{if(active)setDetailBusy(false)})
  return()=>{active=false}
 },[selected,revision,app.formSaving])
 const summary=data.summary?.[0]||{}
 const pagination=data.pagination?.[0]||{}
 const employee=profile?.employee?.[0]
 const controls=profile?.employment_controls?.[0]
 useEffect(()=>{setChange({action:'',reason:'',property:'',department:'',designation_record:'',designation:''});setTransitionOptions(null);setTransitionError('')},[selected,revision])
 const prepareTransfer=async()=>{if(transitionLock.current)return;transitionLock.current=true;setTransitionBusy(true);setTransitionError('');try{setTransitionOptions(await readBackendPayload('employees/registration-options'))}catch(e){setTransitionError(errorMessage(e))}finally{transitionLock.current=false;setTransitionBusy(false)}}
 const applyTransition=async()=>{
  if(!employee||!controls?.can_apply||transitionLock.current||change.reason.trim().length<12||!change.action)return
  if(!(await confirmAction('Apply this employment action now? Login credentials will be disabled. This does not settle any payroll or cashier balance.')))return
  transitionLock.current=true;setTransitionBusy(true);setTransitionError('')
  try{
   const payload:Row={action:change.action,effective_date:controls.today,reason:change.reason.trim(),expected_event:controls.latest_event||null}
   if(change.action==='transfer')Object.assign(payload,{property:change.property,department:change.department,designation_record:change.designation_record||null,designation:change.designation})
   await createBackendRecord('employees/'+encodeURIComponent(str(employee.id))+'/employment-transition',payload)
   app.showToast('Employment action recorded. Login access disabled.');setPage(1);setRevision(v=>v+1);void app.refreshData()
  }catch(e){setTransitionError(errorMessage(e))}finally{transitionLock.current=false;setTransitionBusy(false)}
 }
 const search=()=>{if(transitionLock.current||app.formSaving)return;setSelected('');setFilters({...draft});setPage(1)}
 const edit=()=>{
  if(!employee||!canEdit||app.formSaving)return
  app.openEdit(str(employee.id),'employees',{
   firstName:employee.first_name,lastName:employee.last_name,email:employee.email,contact:employee.phone,
   branch:employee.property,department:employee.department,designation:employee.designation,gender:employee.gender,
   dateJoined:employee.date_joined||'',address:employee.address,status:employee.employment==='active'?'Active':'Inactive',photo:employee.photo,
   registrationPropertyId:employee.property_id,registrationDepartmentId:employee.department_id,registrationDesignationId:employee.designation_id,
  })
 }
 return <section className="employee-directory enterprise-workspace">
  <OperationalHeader area="Human Resources / People" title="Employee Directory" description="Employment records and system access, in one place." icon="badge" actions={<div className="ed-actions"><button onClick={()=>{setPage(1);setRevision(v=>v+1)}} disabled={busy||transitionBusy||app.formSaving}><Icon name="refresh" size={18}/> Refresh</button>{canAdd&&<button className="ed-primary" onClick={()=>app.openCreate('employees','Employee management')} disabled={app.formSaving}><Icon name="person_add" size={18}/> Register employee</button>}</div>}/>
  <div className="ed-stats">{[['Total employees','total','groups'],['Active employment','active','badge'],['Enabled logins','enabled','verified_user'],['Access / password pending','pending','pending_actions']].map(([label,key,icon])=><article key={key}><Icon name={icon} size={22}/><span>{label}</span><strong>{busy||error||summary[key]==null?'—':str(summary[key])}</strong></article>)}</div>
  <section className="ed-panel"><div className="ed-section-heading"><h2>People register</h2><span>Counts reflect the applied filters</span></div>
   <form className="ed-filters" onSubmit={e=>{e.preventDefault();search()}}>
   <label>Search employees<input value={draft.search} maxLength={150} placeholder="Name, ID or job title" onChange={e=>setDraft(o=>({...o,search:e.target.value}))}/></label>
   <label>Property<select value={draft.property} onChange={e=>setDraft(o=>({...o,property:e.target.value}))}><option value="">All properties</option>{(data.properties||[]).map(p=><option value={str(p.id)} key={str(p.id)}>{str(p.name)}</option>)}</select></label>
   <label>Department<select value={draft.department} onChange={e=>setDraft(o=>({...o,department:e.target.value}))}><option value="">All departments</option>{(data.departments||[]).map(d=><option value={str(d.id)} key={str(d.id)}>{str(d.name)}</option>)}</select></label>
   <label>Employment<select value={draft.employment} onChange={e=>setDraft(o=>({...o,employment:e.target.value}))}><option value="all">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select></label>
   <label>System access<select value={draft.access} onChange={e=>setDraft(o=>({...o,access:e.target.value}))}><option value="all">All access states</option>{(data.access_states||[]).map(a=><option value={str(a.id)} key={str(a.id)}>{str(a.name)}</option>)}</select></label>
   <div className="ed-actions"><button className="ed-primary" type="submit" disabled={busy||transitionBusy||app.formSaving}>Search</button><button type="button" disabled={busy||transitionBusy||app.formSaving} onClick={()=>{setDraft(emptyFilters);setFilters(emptyFilters);setPage(1);setSelected('')}}>Clear</button></div>
   </form>
   {error&&<p role="alert" className="ed-error">{error}</p>}
   {busy?<div className="axis-hr-skeleton" role="status" aria-label="Loading employee records">{Array.from({length:6},(_,i)=><span key={i}/>)}</div>:!error&&<><div className="ed-table-scroll"><table className="ed-table"><thead><tr><th>Employee</th><th>Designation / department</th><th>Property</th><th>Joined</th><th>Employment</th><th>System access</th><th>Action</th></tr></thead><tbody>{(data.employees||[]).map(e=><tr key={str(e.id)}><td><div className="ed-person"><Avatar src={str(e.photo)} name={str(e.name)} size={42}/><div><strong>{str(e.name)}</strong><small>{str(e.employee_code)}</small></div></div></td><td><strong>{str(e.designation)}</strong><small>{str(e.department)}</small></td><td>{str(e.property)}</td><td>{date(e.date_joined)}</td><td><span className={'ed-status '+(e.employment==='active'?'good':'muted')}>{e.employment==='active'?'Active':'Inactive'}</span></td><td><span className={'ed-status '+accessTone(e.access_state)}>{str(e.access_label)}</span></td><td><button disabled={transitionBusy||app.formSaving} aria-pressed={selected===str(e.id)} onClick={event=>{profileTrigger.current=event.currentTarget;setTab('overview');setSelected(str(e.id))}}>View profile</button></td></tr>)}</tbody></table></div>{!data.employees?.length&&<p className="ed-empty">No employees match the selected filters.</p>}<div className="ed-pagination"><span>{str(pagination.total??0)} records · Page {page} of {str(pagination.pages??1)}</span><button disabled={page<=1||busy||transitionBusy||app.formSaving} onClick={()=>setPage(p=>p-1)}>Previous</button><button disabled={page>=Number(pagination.pages||1)||busy||transitionBusy||app.formSaving} onClick={()=>setPage(p=>p+1)}>Next</button></div></>}
  </section>
  {selected&&<section ref={profileRef} tabIndex={-1} className="ed-panel ed-profile axis-employee-profile" aria-label="Employee profile"><div className="ed-section-heading"><h2>Employee profile</h2><button disabled={transitionBusy||app.formSaving} onClick={closeProfile} aria-label="Close employee profile">Close</button></div>{detailBusy?<div className="axis-document-skeleton" role="status" aria-label="Loading employee profile" style={{padding:16}}>{Array.from({length:6},(_,i)=><span key={i}/>)}</div>:profileError?<p className="ed-error" role="alert">{profileError}</p>:employee&&<>
  <div className="ed-profile-hero"><Avatar src={str(employee.photo)} name={str(employee.name)} size={82}/><div><h2>{str(employee.name)}</h2><p>{str(employee.designation)} · {str(employee.department)}</p><small>{str(employee.employee_code)}</small><div className="ed-actions"><span className={'ed-status '+(employee.employment==='active'?'good':'muted')}>{employee.employment==='active'?'Active employment':'Inactive employment'}</span><span className={'ed-status '+accessTone(employee.access_state)}>{str(employee.access_label)}</span></div></div>{canEdit&&<button className="ed-primary" onClick={edit} disabled={app.formSaving}>Edit employee</button>}</div>
  <div className="ed-tabs"><button aria-pressed={tab==='overview'} onClick={()=>setTab('overview')}>Personal & employment</button><button aria-pressed={tab==='access'} onClick={()=>setTab('access')}>System access & history</button><button aria-pressed={tab==='employment'} onClick={()=>setTab('employment')}>Employment lifecycle</button></div>
  {tab==='employment'?<div className="ed-access"><h3>Employment lifecycle</h3><p>Actions take effect today ({str(controls?.today)}). Suspension revokes login only. Transfers and separations require operational and payroll clearance.</p><div className="ed-details">{[['Open cashier tills',controls?.open_tills],['Open POS checks',controls?.open_pos_checks],['Active payroll profile',controls?.active_payroll_profile?'Yes':'No'],['Unposted payroll entries',controls?.unposted_payroll_entries],['Outstanding advance records',controls?.outstanding_advances]].map(([label,value])=><div key={str(label)}><span>{str(label)}</span><strong>{str(value)}</strong></div>)}</div>{controls?.can_apply&&<form className="ed-filters" onSubmit={e=>{e.preventDefault();void applyTransition()}}><label>Action<select value={change.action} disabled={transitionBusy} onChange={e=>{const action=e.target.value;setChange(o=>({...o,action,property:str(employee.property_id),department:str(employee.department_id),designation_record:str(employee.designation_id),designation:str(employee.designation)}));if(action==='transfer')void prepareTransfer()}}><option value="">Select action</option>{(employee.employment==='active'?[['suspend_access','Suspend login access'],['transfer','Transfer / change assignment'],['resignation','Record resignation'],['termination','Record termination'],['retirement','Record retirement']]:[['rehire','Re-employ']]).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>{change.action==='transfer'&&<><label>Destination property<select disabled={!transitionOptions||transitionBusy} value={change.property} onChange={e=>setChange(o=>({...o,property:e.target.value}))}><option value="">Select property</option>{(transitionOptions?.properties||[]).map(o=><option key={str(o.id)} value={str(o.id)}>{str(o.name)}</option>)}</select></label><label>Department<select disabled={!transitionOptions||transitionBusy} value={change.department} onChange={e=>setChange(o=>({...o,department:e.target.value,designation_record:'',designation:''}))}><option value="">Select department</option>{(transitionOptions?.departments||[]).map(o=><option key={str(o.id)} value={str(o.id)}>{str(o.name)}</option>)}</select></label><label>Designation<select disabled={!transitionOptions||transitionBusy} value={change.designation_record} onChange={e=>setChange(o=>({...o,designation_record:e.target.value,designation:str(transitionOptions?.designations?.find(row=>str(row.id)===e.target.value)?.title)}))}><option value="">Manual job title</option>{(transitionOptions?.designations||[]).filter(o=>str(o.department)===change.department).map(o=><option key={str(o.id)} value={str(o.id)}>{str(o.title)}</option>)}</select></label>{!change.designation_record&&<label>Job title<input maxLength={100} value={change.designation} onChange={e=>setChange(o=>({...o,designation:e.target.value}))}/></label>}</>}<label>Documented reason<input value={change.reason} maxLength={500} onChange={e=>setChange(o=>({...o,reason:e.target.value}))}/></label><button type="submit" className="ed-primary" disabled={transitionBusy||!change.action||change.reason.trim().length<12||(change.action==='transfer'&&(!transitionOptions||!change.property||!change.department||!change.designation))}>Apply action</button></form>}{transitionError&&<p className="ed-error" role="alert">{transitionError}</p>}<h3>Employment history</h3>{(profile?.employment_history||[]).map(event=><article className="ed-history" key={str(event.id)}><strong>{str(event.action).replaceAll('_',' ')} · {str(event.effective_date)}</strong><small>Recorded by {str(event.actor)} · {date(event.recorded_at)}</small><p>{str(event.reason)}</p><p>{str(event.before?.property)} / {str(event.before?.designation)} → {str(event.after?.property)} / {str(event.after?.designation)}</p><p>Employment: {event.before?.employment_active?'Active':'Inactive'} → {event.after?.employment_active?'Active':'Inactive'} · Login disabled</p></article>)}{!profile?.employment_history?.length&&<p>No lifecycle changes recorded.</p>}{controls?.more&&<p>Latest 50 employment events shown.</p>}</div>:tab==='overview'?<div className="ed-details">{[['First name',employee.first_name],['Last name',employee.last_name],['Gender',employee.gender],['Phone',employee.phone],['Email',employee.email],['Address',employee.address],['Property',employee.property],['Department',employee.department],['Designation',employee.designation],['Joined',date(employee.date_joined)]].map(([label,value])=><div key={str(label)}><span>{str(label)}</span><strong>{str(value)||'Not provided'}</strong></div>)}</div>:<div className="ed-access"><div className="ed-details">{[['Assigned role',employee.role],['System access',employee.access_label],['Last successful login',employee.last_login?new Date(str(employee.last_login)).toLocaleString('en-UG',{timeZone:'Africa/Kampala'}):'Not recorded'],...(it?[['Username',employee.username]]:[])].map(([label,value])=><div key={str(label)}><span>{str(label)}</span><strong>{str(value)||'—'}</strong></div>)}</div><h3>Authorized outlets</h3><div className="ed-actions">{(profile?.outlets||[]).map(o=><span key={str(o.id)} className="ed-status muted">{str(o.name)}{o.primary?' · Primary':''}</span>)}{!profile?.outlets?.length&&<p>No active outlet assignments recorded.</p>}</div><h3>Access request history</h3>{(profile?.access_history||[]).map(r=><article className="ed-history" key={str(r.id)}><strong>{str(r.requested_role)} · {str(r.status)}</strong><small>{date(r.requested_at)} · Requested by {str(r.requested_by)}</small><p>{str(r.reason)}</p>{r.reviewed_by&&<p>Review by {str(r.reviewed_by)}: {str(r.review_note)}</p>}{r.fulfilled_by&&<p>Fulfilled by {str(r.fulfilled_by)} · {date(r.fulfilled_at)}</p>}{r.cancelled_by&&<p>Cancelled by {str(r.cancelled_by)}: {str(r.cancellation_note)}</p>}</article>)}{!profile?.access_history?.length&&<p>No access requests recorded in your authorized scope.</p>}{profile?.history_meta?.[0]?.more&&<p>Latest 50 requests shown. Use the request register for older records.</p>}<div className="ed-actions"><button onClick={()=>app.navTo('employee-access-requests','Employee access requests')}>Open access requests</button>{it&&<button onClick={()=>app.navTo('access-management','User accounts')}>Open user accounts</button>}</div></div>}
  </>}</section>}
 </section>
}
