import { useCallback, useEffect, useState } from 'react'
import { readBackendPayload } from '../lib/api'
import { Icon } from '../components/Icon'

interface Overview {
 as_of: string; scope: string; sessions: number; session_distribution: {label:string; count:number}[];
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
 const refresh=useCallback(async()=>{setLoading(true);setError('');try{setData(await readBackendPayload<Overview>('security-centre/'))}catch(e){setData(null);setError(e instanceof Error?e.message:'Security data unavailable')}finally{setLoading(false)}},[])
 useEffect(()=>{void refresh()},[refresh])
 const cards=[
  ['monitor','Active sessions',data?.sessions,'Unexpired API credentials; not live devices','neutral'],
  ['lock','Failed login attempts',data?.failed_logins,'Recorded failures · 7 days','danger'],
  ['warning','Suspicious activities',data?.suspicious_count,'Repeated-failure IP signals · 24 hours','warning'],
  ['person_off','Account restrictions',data?.restricted_count,'Disabled / setup / employment restrictions','danger'],
  ['description','Security audit logs',data?.audit_count,'Recorded account-related events','neutral'],
  ['storage','Database backup status',data?.backup.status,'Requires verified backup evidence','warning'],
 ] as const
 const max=Math.max(1,...(data?.failed_login_trend.map(x=>x.count)||[]))
 const first=data?.session_distribution[0]
 const split=data?.sessions&&first?first.count/data.sessions*100:0
 return <section className="security-centre" aria-label="Tafiti AXIS Security Centre">
  <header className="security-hero"><span className="security-emblem"><Icon name="verified_user" size={32}/></span><div><h1>Tafiti AXIS Security Centre</h1><p>Administrative security overview · Installation-wide</p></div><div className="security-refresh"><span>{data?'Updated '+format(data.as_of):'Live data pending'}</span><button type="button" onClick={()=>void refresh()} disabled={loading}>{loading?'Loading…':'Refresh'}</button></div></header>
  {error&&<p role="alert" className="security-error">{error}</p>}
  <div className="security-kpis">{cards.map(([icon,title,value,detail,tone])=><article className="security-card" key={title}><header><span data-tone={tone}><Icon name={icon} size={20}/></span><h2>{title}</h2></header><strong>{typeof value==='number'?value.toLocaleString('en-UG'):value??'—'}</strong><small>{detail}</small></article>)}</div>
  <div className="security-middle">
   <section className="security-panel security-charts"><div><h2>Failed login attempts (7 days)</h2>{data?<div className="security-bars" aria-label="Daily recorded login failures">{data.failed_login_trend.map(row=><div key={row.date}><strong>{row.count}</strong><span style={{height:row.count/max*120}}/><small>{row.date.slice(5)}</small></div>)}</div>:<p>Data unavailable</p>}</div><div><h2>Session distribution</h2><div className="security-donut" style={{background:data?.sessions?'conic-gradient(#36514B 0% '+split+'%, #D4A62A '+split+'% 100%)':'var(--border)'}}><span><strong>{data?.sessions??'—'}</strong><small>API credentials</small></span></div>{data?.session_distribution.map(row=><p className="security-legend" key={row.label}>{label(row.label)} <strong>{row.count}</strong></p>)}</div></section>
   <section className="security-panel"><h2>Recent suspicious activities</h2><p className="security-note">5 or more recorded failures from one IP in 24 hours. Signals require investigation.</p><div className="security-scroll"><table><thead><tr><th>Last seen</th><th>Masked IP</th><th>Attempts</th><th>Severity</th><th>Status</th></tr></thead><tbody>{data?.suspicious.map((row,i)=><tr key={i}><td>{format(row.last_seen)}</td><td>{row.source}</td><td>{row.count}</td><td><span className="security-chip" data-tone={row.severity==='high'?'danger':'warning'}>{row.severity}</span></td><td>Needs review</td></tr>)}</tbody></table>{data?.suspicious.length===0&&<p>No matching recorded signals.</p>}{!data&&<p>Data unavailable.</p>}</div></section>
  </div>
  <div className="security-bottom">
   <section className="security-panel"><h2>Restricted accounts</h2><div className="security-scroll"><table><thead><tr><th>Account</th><th>Reason</th><th>Status</th></tr></thead><tbody>{data?.restricted.map((row,i)=><tr key={i}><td>{row.user}</td><td>{row.reason}</td><td><span className="security-chip" data-tone="danger">{row.status}</span></td></tr>)}</tbody></table>{data?.restricted.length===0&&<p>No restricted accounts recorded.</p>}{!data&&<p>Data unavailable.</p>}</div></section>
   <section className="security-panel"><h2>Backup health</h2>{[['Last backup',data?.backup.last_backup],['Restore test',data?.backup.restore_test],['Retention',data?.backup.retention],['Storage health',data?.backup.storage_health]].map(([title,value])=><div className="security-backup-row" key={title}><span>{title}</span><strong>{value??'Unverified'}</strong></div>)}<p className="security-note">Backup monitoring is not connected. Database availability does not establish backup success.</p></section>
   <section className="security-panel"><h2>Security audit logs</h2><div className="security-log">{data?.audit.map(row=><div key={row.id}><time>{format(row.time)}</time><span>{label(row.action)}<small>{row.actor}</small></span></div>)}{data?.audit.length===0&&<p>No account-related events recorded.</p>}{!data&&<p>Data unavailable.</p>}</div></section>
  </div><footer>Admin access only · Recorded security events · Backup verification pending · Times in Kampala</footer>
 </section>
}
