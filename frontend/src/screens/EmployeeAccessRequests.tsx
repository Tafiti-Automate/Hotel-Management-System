import {confirmAction} from '../lib/systemDialogs'
import { useEffect,useState } from 'react'
import { readBackendPayload,createBackendRecord,errorMessage } from '../lib/api'
import type { Row } from '../lib/data'
import { useApp } from '../state/AppContext'
const root='employee-access-requests'
const str=(v:unknown)=>String(v??'')
export default function EmployeeAccessRequests(){
 const app=useApp()
 const it=app.user.isSuperuser||app.user.role.toLowerCase()==='system administrator'
 const [data,setData]=useState<Record<string,Row[]>>({})
 const [candidates,setCandidates]=useState<Row[]>([])
 const [status,setStatus]=useState('open')
 const [search,setSearch]=useState('')
 const [candidateSearch,setCandidateSearch]=useState('')
 const [employee,setEmployee]=useState('')
 const [role,setRole]=useState('')
 const [reason,setReason]=useState('')
 const [selected,setSelected]=useState<Row|null>(null)
 const [note,setNote]=useState('')
 const [options,setOptions]=useState<Record<string,Row[]>|null>(null)
 const [outlets,setOutlets]=useState<string[]>([])
 const [primary,setPrimary]=useState('')
 const [password,setPassword]=useState('')
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 const refresh=async()=>{setData(await readBackendPayload(root+'?'+new URLSearchParams({status,search}).toString()))}
 const load=async()=>{setBusy(true);setError('');try{await refresh()}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 useEffect(()=>{void load()},[])
 const run=async(action:()=>Promise<void>)=>{if(busy)return;setBusy(true);setError('');setNotice('');try{await action()}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 const close=()=>{setSelected(null);setOptions(null);setPassword('');setNote('');setOutlets([]);setPrimary('')}
 const choose=(row:Row)=>{close();setSelected(row)}
 const submit=()=>run(async()=>{await createBackendRecord(root,{employee,requested_role:role,reason});setEmployee('');setReason('');setCandidates([]);setNotice('Access request submitted. No login access granted.');await refresh()})
 const review=(decision:string)=>run(async()=>{if(!selected)return;await createBackendRecord(root+'/'+str(selected.id)+'/review',{decision,note});close();setNotice('Request '+decision+'.');await refresh()})
 const prepare=()=>run(async()=>{if(!selected)return;const result=await readBackendPayload(root+'/'+str(selected.id)+'/fulfill');setOptions(result);const valid=new Set((result.outlets||[]).map(o=>str(o.id)));const assigned=(result.assigned||[]).filter(o=>valid.has(str(o.id)));setOutlets(result.policy?.[0]?.assignable?assigned.map(o=>str(o.id)):[]);setPrimary(result.policy?.[0]?.assignable?str(assigned.find(o=>o.primary)?.id):'')})
 const fulfill=()=>run(async()=>{if(!selected||!options)return;if(!(await confirmAction('Activate the approved employee role and issue a temporary password?')))return;await createBackendRecord(root+'/'+str(selected.id)+'/fulfill',{password,outlet_ids:outlets,primary_outlet_id:primary||null});close();setNotice('Account provisioned. Employee must complete first-login password setup.');await refresh()})
 const assignable=Boolean(options?.policy?.[0]?.assignable)
 const required=Boolean(options?.policy?.[0]?.required)
 return <section className="enterprise-workspace access-page">
 <div className="access-heading"><div><h1>Employee access requests</h1><p>{it?'Review HR requests and provision approved accounts.':'Request system access for an employee. IT reviews and provisions accounts.'}</p></div></div>
 {error&&<p className="access-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
 {!it&&<section className="access-card" style={{padding:16,marginBottom:16}}><h2>New access request</h2><div className="access-form-grid">
 <label className="access-field"><span>Employee search</span><input value={candidateSearch} onChange={e=>setCandidateSearch(e.target.value)} placeholder="Name or employee code" disabled={busy}/></label>
 <button className="access-primary" disabled={busy} onClick={()=>void run(async()=>{setCandidates((await readBackendPayload(root+'/candidates?'+new URLSearchParams({search:candidateSearch}).toString())).employees||[]);setEmployee('')})}>Find employees</button>
 <label className="access-field"><span>Employee</span><select value={employee} onChange={e=>setEmployee(e.target.value)}><option value="">Select employee</option>{candidates.map(c=><option key={str(c.id)} value={str(c.id)}>{str(c.name)} · {str(c.property)} · {str(c.code)}</option>)}</select></label>
 <label className="access-field"><span>Requested role</span><select value={role} onChange={e=>setRole(e.target.value)}><option value="">Select role</option>{(data.roles||[]).map(r=><option key={str(r.name)}>{str(r.name)}</option>)}</select></label>
 <label className="access-field"><span>Business justification</span><textarea maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></label>
 </div><button className="access-primary" disabled={busy||!employee||!role||reason.trim().length<12} onClick={()=>void submit()}>Submit for IT review</button></section>}
 <section className="access-card" style={{padding:16}}><h2>Request register</h2><div className="access-form-grid"><label className="access-field"><span>Status</span><select value={status} onChange={e=>setStatus(e.target.value)}>{['open','all','pending','approved','rejected','cancelled','fulfilled'].map(s=><option key={s}>{s}</option>)}</select></label><label className="access-field"><span>Search</span><input value={search} onChange={e=>setSearch(e.target.value)}/></label><button className="access-primary" disabled={busy} onClick={()=>void load()}>Search / Refresh</button></div>
 <div style={{overflowX:'auto'}}><table className="hs-table"><thead><tr>{['Employee','Property','Requested role','Requested by','Status','Action'].map(v=><th key={v}>{v}</th>)}</tr></thead><tbody>{(data.requests||[]).map(r=><tr key={str(r.id)}><td>{str(r.employee)}<br/><small>{str(r.employee_code)}</small></td><td>{str(r.property)}</td><td>{str(r.requested_role)}</td><td>{str(r.requested_by)}</td><td>{str(r.status)}</td><td><button disabled={busy} onClick={()=>choose(r)}>View request</button></td></tr>)}</tbody></table></div>{!data.requests?.length&&<p>No matching requests.</p>}</section>
 {selected&&<section className="access-card" style={{padding:16,marginTop:16}}><div className="access-heading"><h2>{str(selected.employee)} · {str(selected.requested_role)}</h2><button disabled={busy} onClick={close}>Close</button></div><p>{str(selected.property)} · {str(selected.department)} · {str(selected.status)}</p><p>Requested by {str(selected.requested_by)} · {str(selected.requested_at)}</p><p>Justification: {str(selected.reason)}</p>{selected.reviewed_by&&<p>Review: {str(selected.reviewed_by)} · {str(selected.review_note)}</p>}{selected.fulfilled_by&&<p>Provisioned by {str(selected.fulfilled_by)} · {str(selected.fulfilled_at)}</p>}{selected.cancelled_by&&<p>Cancelled by {str(selected.cancelled_by)} · {str(selected.cancellation_note)}</p>}
 {['pending','approved'].includes(str(selected.status))&&!options&&<><label className="access-field"><span>Decision / cancellation reason</span><textarea maxLength={500} value={note} onChange={e=>setNote(e.target.value)}/></label><div className="hs-inline-actions">
 {it&&selected.status==='pending'&&<><button className="access-primary" disabled={busy||note.trim().length<12} onClick={()=>void review('approved')}>Approve request</button><button disabled={busy||note.trim().length<12} onClick={()=>void review('rejected')}>Reject request</button></>}
 <button disabled={busy||note.trim().length<12} onClick={()=>void review('cancelled')}>Cancel request</button>
 {it&&selected.status==='approved'&&<button className="access-primary" disabled={busy} onClick={()=>void prepare()}>Provision approved account</button>}</div></>}
 {options&&<div className="access-form-grid"><h3>Activate approved role</h3><p>{str(selected.requested_role)} · {str(selected.property)}</p>
 {assignable&&<div><strong>Authorized outlets</strong>{(options.outlets||[]).map(o=><label className="access-check" key={str(o.id)}><input type="checkbox" checked={outlets.includes(str(o.id))} disabled={busy} onChange={e=>{const id=str(o.id);const next=e.target.checked?[...outlets,id]:outlets.filter(v=>v!==id);setOutlets(next);setPrimary(next.includes(primary)?primary:next[0]||'')}}/><span>{str(o.name)}</span></label>)}<label className="access-field"><span>Primary outlet</span><select value={primary} onChange={e=>setPrimary(e.target.value)}><option value="">Select primary outlet</option>{(options.outlets||[]).filter(o=>outlets.includes(str(o.id))).map(o=><option key={str(o.id)} value={str(o.id)}>{str(o.name)}</option>)}</select></label></div>}
 <label className="access-field"><span>Temporary password (24 hours)</span><input type="password" autoComplete="new-password" minLength={12} maxLength={256} value={password} onChange={e=>setPassword(e.target.value)}/></label><button className="access-primary" disabled={busy||password.length<12||(required&&(!outlets.length||!outlets.includes(primary)))} onClick={()=>void fulfill()}>Confirm provisioning</button></div>}
 </section>}
 </section>
}
