import { useCallback, useEffect, useRef, useState } from 'react'
import { captureSessionGuard, incidentAction, readBackendPayload } from '../lib/api'

type Incident = {id:string;title:string;category:string;severity:string;status:string;source:string;description:string;created_at:string;created_by:string;acknowledged_by:string|null;acknowledgement_note:string;resolved_by:string|null;resolution_note:string}
type JobRun = {id:string;status:string;started_at:string;finished_at:string|null;error_code:string;result:{created?:number}}
type Maintenance = {status:string;last_success:string|null;expected_interval_minutes:number;runs:JobRun[]}
type Overview = {maintenance?:Maintenance;counts:{open:number;acknowledged:number;resolved:number;critical_active:number};total:number;limit:number;results:Incident[]}
const categories=['application','payment','backup','scheduled_job','deployment','security','maintenance']
const severities=['critical','high','medium','low']
const readable=(value:string)=>value.replace(/_/g,' ')
const blank={title:'',category:'application',severity:'medium',description:''}

export default function IncidentRegister(){
 const [data,setData]=useState<Overview|null>(null),[status,setStatus]=useState('active'),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [form,setForm]=useState(blank),[busy,setBusy]=useState(false),[loading,setLoading]=useState(true)
 const [selected,setSelected]=useState<Incident|null>(null),[note,setNote]=useState('')
 const requestId=useRef<string|null>(null), sequence=useRef(0), lock=useRef(false)
 const refresh=useCallback(async()=>{
  const current=captureSessionGuard(), seq=++sequence.current
  setLoading(true);setError('')
  try{
   const value=await readBackendPayload<Overview>('system-incidents/?status='+status)
   if(!value?.counts||!Array.isArray(value.results))throw Error('Invalid incident response')
   if(current()&&seq===sequence.current)setData(value)
  }catch(e){if(current()&&seq===sequence.current){setData(null);setError(e instanceof Error?e.message:'Incidents unavailable')}}
  finally{if(current()&&seq===sequence.current)setLoading(false)}
 },[status])
 useEffect(()=>{void refresh();return()=>{sequence.current++}},[refresh])
 const run=async(path:string,body:Record<string,unknown>,success:string,done?:()=>void)=>{
  if(lock.current)return
  lock.current=true;setBusy(true);setError('');setNotice('')
  const current=captureSessionGuard()
  try{
   const result=await incidentAction(path,body)
   if(!current())return
   done?.()
   setNotice(path.endsWith('/scan/')?success+' '+String((result as {created:number})?.created??'—')+' new incident(s).':success)
   await refresh()
  }catch(e){if(current())setError(e instanceof Error?e.message:'Incident action unavailable. Refresh before retrying.')}
  finally{lock.current=false;if(current())setBusy(false)}
 }
 const submit=()=>{
  if(!requestId.current)requestId.current=crypto.randomUUID()
  void run('system-incidents/',{...form,id:requestId.current},'Incident recorded.',()=>{setForm(blank);requestId.current=null})
 }
 return <section className="security-panel incident-register" aria-label="Incident register">
  <h2>Incident register</h2>
  <p className="security-note">Administrator-only · Installation-wide. Payment scans record exceptions, never initiate or settle payments. External alerts are not connected.</p>
  <div className="incident-counts">{Object.entries(data?.counts??{}).map(([key,value])=><div key={key}><small>{readable(key)}</small><strong>{value}</strong></div>)}</div>
  {error&&<p role="alert" className="security-error">{error}</p>}
  {notice&&<p role="status">{notice}</p>}
  <div className="incident-actions">
   <button type="button" disabled={busy||loading} onClick={()=>void refresh()}>Refresh incidents</button>
   <button type="button" disabled={busy||loading} onClick={()=>void run('system-incidents/scan/',{},'Payment scan complete.')}>Scan payment exceptions</button>
   <label>Show <select value={status} disabled={busy} onChange={e=>{setSelected(null);setData(null);setStatus(e.target.value)}}><option value="active">Active</option><option value="resolved">Resolved</option></select></label>
  </div>
  <details><summary>Scheduled maintenance history</summary>
   <p className="security-note">Payment exception scan · expected every 5 minutes. Scheduler must be configured externally. Last success: {data?.maintenance?.last_success?new Date(data.maintenance.last_success).toLocaleString('en-UG',{timeZone:'Africa/Kampala'}):'Unverified'}.</p>
   <p><strong>{data?.maintenance?.status??'Unverified'}</strong></p>
   <div className="security-scroll"><table><thead><tr><th>Started (Kampala)</th><th>Status</th><th>New incidents</th><th>Result</th></tr></thead><tbody>{data?.maintenance?.runs.map(run=><tr key={run.id}><td>{new Date(run.started_at).toLocaleString('en-UG',{timeZone:'Africa/Kampala'})}</td><td>{run.status}</td><td>{run.result?.created??'—'}</td><td>{run.error_code|| (run.finished_at?'Completed':'Awaiting completion')}</td></tr>)}</tbody></table></div>
   {!data?.maintenance?.runs.length&&<p>No verified scheduled executions.</p>}
  </details>
  <details><summary>Report an incident</summary>
   <form className="incident-form" onSubmit={e=>{e.preventDefault();submit()}}>
    <label>Title<input required minLength={4} maxLength={120} value={form.title} disabled={busy} onChange={e=>setForm({...form,title:e.target.value})}/></label>
    <label>Category<select value={form.category} disabled={busy} onChange={e=>setForm({...form,category:e.target.value})}>{categories.map(x=><option key={x} value={x}>{readable(x)}</option>)}</select></label>
    <label>Severity<select value={form.severity} disabled={busy} onChange={e=>setForm({...form,severity:e.target.value})}>{severities.map(x=><option key={x}>{x}</option>)}</select></label>
    <label className="incident-wide">Description (no credentials, customer or payment details)<textarea required minLength={12} maxLength={500} value={form.description} disabled={busy} onChange={e=>setForm({...form,description:e.target.value})}/></label>
    <div className="incident-actions"><button type="submit" disabled={busy||loading}>Record incident</button><button type="button" disabled={busy} onClick={()=>{setForm(blank);requestId.current=null}}>Clear report</button></div>
   </form>
  </details>
  {loading&&<p>Loading incidents…</p>}
  {!loading&&data?.results.length===0&&<p>No incidents in this view.</p>}
  {!loading&&data&&<p className="security-note">Showing {data.results.length} of {data.total} records (latest first).</p>}
  <div className="security-scroll"><table><thead><tr><th>Incident</th><th>Severity</th><th>Status</th><th>Action</th></tr></thead><tbody>{data?.results.map(row=><tr key={row.id}>
   <td><strong>{row.title}</strong><small className="incident-detail">{readable(row.category)} · {new Date(row.created_at).toLocaleString('en-UG')}</small></td>
   <td><span className="security-chip" data-tone={row.severity==='critical'||row.severity==='high'?'danger':'warning'}>{row.severity}</span></td><td>{row.status}</td>
   <td><button type="button" disabled={busy} onClick={()=>{setSelected(row);setNote('')}}>View details</button></td>
  </tr>)}</tbody></table></div>
  {selected&&<div className="incident-selection"><h3>{selected.title}</h3><p>{selected.description}</p><p>Reported by {selected.created_by} · {selected.source}</p>
   {selected.acknowledged_by&&<p>Acknowledged by {selected.acknowledged_by}: {selected.acknowledgement_note}</p>}
   {selected.resolved_by&&<p>Resolved by {selected.resolved_by}: {selected.resolution_note}</p>}
   {selected.status!=='resolved'&&<form onSubmit={e=>{e.preventDefault();const action=selected.status==='open'?'acknowledge':'resolve';void run('system-incidents/'+selected.id+'/transition/',{action,note},'Incident updated.',()=>{setSelected(null);setNote('')})}}>
    <label>{selected.status==='open'?'Acknowledgment':'Resolution'} note<textarea required minLength={12} maxLength={500} value={note} disabled={busy} onChange={e=>setNote(e.target.value)}/></label>
    <button type="submit" disabled={busy}>{selected.status==='open'?'Acknowledge':'Resolve'}</button>
   </form>}
   <button type="button" disabled={busy} onClick={()=>setSelected(null)}>Close details</button>
  </div>}
 </section>
}
