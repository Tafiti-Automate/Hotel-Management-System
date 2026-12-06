import { useCallback, useEffect, useState } from 'react'
import { readBackendPayload, createBackendRecord } from '../lib/api'
import { Icon } from '../components/Icon'

interface Credential {user_id:string; user:string; issued_at:string; account_type:string; can_revoke:boolean}
interface Overview {
 as_of: string; scope: string; sessions: number; session_distribution: {label:string; count:number}[];
 session_records?:Credential[];
 failed_logins:number; failed_login_trend:{date:string;count:number}[];
 suspicious_count:number; suspicious:{source:string; count:number; last_seen:string; severity:string}[];
 restricted_count:number; restricted:{user:string;reason:string;status:string}[];
 audit_count:number; audit:{id:string;time:string;action:string;actor:string}[];
 backup:{status:string;last_backup:string|null;restore_test:string|null;retention:string|null;storage_health:string|null};
}
const format=(value:string)=>new Date(value).toLocaleString('en-UG',{timeZone:'Africa/Kampala',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})
const label=(s:string)=>s.replace(/_/g,' ')
export default function SecurityCentre(){
 const [data,setData]=useState<Overview|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true)
 const [selected,setSelected]=useState<Credential|null>(null),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[actionMessage,setActionMessage]=useState(''),[actionError,setActionError]=useState('')
 const refresh=useCallback(async()=>{setLoading(true);setError('');try{setData(await readBackendPayload<Overview>('security-centre/'))}catch(e){setData(null);setError(e instanceof Error?e.message:'Security data unavailable')}finally{setLoading(false)}},[])
 useEffect(()=>{void refresh()},[refresh])
 const revoke=async()=>{
  if(!selected||busy||reason.trim().length<10)return
  setBusy(true);setActionError('');setActionMessage('')
  try{
   await createBackendRecord('security-centre/sessions/'+encodeURIComponent(selected.user_id)+'/revoke',{issued_at:selected.issued_at,reason:reason.trim()})
   setSelected(null);setReason('');setActionMessage('API credential terminated. The account can sign in again.')
   await refresh()
  }catch(e){setActionError(e instanceof Error?e.message:'Could not confirm termination. Refresh before retrying.')}
  finally{setBusy(false)}
 }
 const cards=[
  ['monitor','Active sessions',data?.sessions,'Unexpired API credentials; not live devices','neutral'],
  ['lock','Failed login attempts',data?.failed_logins,'Recorded failures · 7 days','danger'],
  ['warning','Suspicious activities',data?.suspicious_count,'Repeated-failure IP signals · 24 hours','warning'],
  ['person_off','Account restrictions',data?.restricted_count,'Disabled / setup / employment restrictions','danger'],
  ['description','Security audit logs',data?.audit_count,'Recorded account-related events','neutral'],
  ['storage','Database backup status',data?.backup.status,'External backup evidence · not a live provider check','warning'],
 ] as const
 const max=Math.max(1,...(data?.failed_login_trend.map(x=>x.count)||[]))
 const first=data?.session_distribution[0]
 const split=data?.sessions&&first?first.count/data.sessions*100:0
 return <section className="security-centre" aria-label="Tafiti Security Centre">
  <header className="security-hero"><span className="security-emblem"><Icon name="verified_user" size={32}/></span><div><h1>Tafiti Security Centre</h1><p>Administrative security overview · Installation-wide</p></div><div className="security-refresh"><span>{data?'Updated '+format(data.as_of):'Live data pending'}</span><button type="button" onClick={()=>void refresh()} disabled={loading}>{loading?'Loading…':'Refresh'}</button></div></header>
  {error&&<p role="alert" className="security-error">{error}</p>}
  <div className="security-kpis">{cards.map(([icon,title,value,detail,tone])=><article className="security-card" key={title}><header><span data-tone={tone}><Icon name={icon} size={20}/></span><h2>{title}</h2></header><strong>{typeof value==='number'?value.toLocaleString('en-UG'):value??'—'}</strong><small>{detail}</small></article>)}</div>
  <div className="security-middle">
   <section className="security-panel security-charts"><div><h2>Failed login attempts (7 days)</h2>{data?<div className="security-bars" aria-label="Daily recorded login failures">{data.failed_login_trend.map(row=><div key={row.date}><strong>{row.count}</strong><span style={{height:row.count/max*120}}/><small>{row.date.slice(5)}</small></div>)}</div>:<p>Data unavailable</p>}</div><div><h2>Session distribution</h2><div className="security-donut" style={{background:data?.sessions?'conic-gradient(#36514B 0% '+split+'%, #D4A62A '+split+'% 100%)':'var(--border)'}}><span><strong>{data?.sessions??'—'}</strong><small>API credentials</small></span></div>{data?.session_distribution.map(row=><p className="security-legend" key={row.label}>{label(row.label)} <strong>{row.count}</strong></p>)}</div></section>
   <section className="security-panel"><h2>Recent suspicious activities</h2><p className="security-note">5 or more recorded failures from one IP in 24 hours. Signals require investigation.</p><div className="security-scroll"><table><thead><tr><th>Last seen</th><th>Masked IP</th><th>Attempts</th><th>Severity</th><th>Status</th></tr></thead><tbody>{data?.suspicious.map((row,i)=><tr key={i}><td>{format(row.last_seen)}</td><td>{row.source}</td><td>{row.count}</td><td><span className="security-chip" data-tone={row.severity==='high'?'danger':'warning'}>{row.severity}</span></td><td>Needs review</td></tr>)}</tbody></table>{data?.suspicious.length===0&&<p>No matching recorded signals.</p>}{!data&&<p>Data unavailable.</p>}</div></section>
  </div>
  <div className="security-bottom">
   <section className="security-panel"><h2>Restricted accounts</h2><div className="security-scroll"><table><thead><tr><th>Account</th><th>Reason</th><th>Status</th></tr></thead><tbody>{data?.restricted.map((row,i)=><tr key={i}><td>{row.user}</td><td>{row.reason}</td><td><span className="security-chip" data-tone="danger">{row.status}</span></td></tr>)}</tbody></table>{data?.restricted.length===0&&<p>No restricted accounts recorded.</p>}{!data&&<p>Data unavailable.</p>}</div></section>
   <section className="security-panel"><h2>Backup health</h2>{[['Last backup',data?.backup.last_backup],['Restore test',data?.backup.restore_test],['Retention',data?.backup.retention],['Storage health',data?.backup.storage_health]].map(([title,value])=><div className="security-backup-row" key={title}><span>{title}</span><strong>{value??'Unverified'}</strong></div>)}<p className="security-note">Backup and restore results require evidence from an authorized external job. Recorded evidence is not independent verification.</p></section>
   <section className="security-panel"><h2>Security audit logs</h2><div className="security-log">{data?.audit.map(row=><div key={row.id}><time>{format(row.time)}</time><span>{label(row.action)}<small>{row.actor}</small></span></div>)}{data?.audit.length===0&&<p>No account-related events recorded.</p>}{!data&&<p>Data unavailable.</p>}</div></section>
  </div>
  <details className="security-panel security-session-controls"><summary>Active API credentials · Session management</summary>
   <p className="security-note">Up to 30 most recently issued credentials. Terminating an API credential does not disable the account or end a separate Django admin session.</p>
   {actionMessage&&<p role="status">{actionMessage}</p>}{actionError&&<p className="security-error" role="alert">{actionError}</p>}
   <div className="security-scroll"><table><thead><tr><th>Account</th><th>Issued</th><th>Type</th><th>Action</th></tr></thead><tbody>{data?.session_records?.map(row=><tr key={row.user_id}><td>{row.user}</td><td>{format(row.issued_at)}</td><td>{row.account_type}</td><td>{row.can_revoke?<button type="button" disabled={busy||loading} className="security-revoke" onClick={()=>{setSelected(row);setReason('');setActionError('');setActionMessage('')}}>End API session</button>:<span>Protected</span>}</td></tr>)}</tbody></table>{data?.session_records?.length===0&&<p>No credentials recorded.</p>}{!data?.session_records&&<p>Session detail unavailable.</p>}</div>
   {selected&&<form className="security-revoke-form" onSubmit={e=>{e.preventDefault();void revoke()}}><h3>Confirm termination: {selected.user}</h3><p>The observed API credential will be revoked. The account remains enabled.</p><label>Reason (10–300 characters)<textarea value={reason} onChange={e=>setReason(e.target.value)} minLength={10} maxLength={300} required disabled={busy}/></label><div><button type="button" disabled={busy} onClick={()=>{setSelected(null);setReason('')}}>Cancel</button><button type="submit" className="security-revoke" disabled={busy||reason.trim().length<10}>{busy?'Ending…':'Confirm termination'}</button></div></form>}
  </details><footer>Admin access only · Recorded security events · Backup verification pending · Times in Kampala</footer>
 </section>
}
