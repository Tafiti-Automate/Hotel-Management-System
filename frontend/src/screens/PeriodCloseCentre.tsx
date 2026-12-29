import {confirmAction} from '../lib/systemDialogs'
import {useEffect,useState} from 'react'
import {useApp} from '../state/AppContext'
import {roleKey} from '../lib/access'
import {readBackendPayload,createBackendRecord,errorMessage} from '../lib/api'
import type {Row} from '../lib/data'
const root='financial-reports/period-close'
type Review={id:string;status:string;evidence:Record<string,string>;prepared_by:string;reviewed_by:string;review_note:string;snapshot:Snapshot}
type Snapshot={can_submit:boolean;sections:Record<string,{blockers:string[];evidence:unknown}>}
type Detail={period:Row;current:Snapshot|null;reviews:Review[];evidence_fields:string[]}
const s=(v:unknown)=>String(v??'')
const labels:Record<string,string>={customer:'Customer balances including opening and unobserved accounts',supplier:'Supplier statements, credits and legacy GL linkage',inventory:'Inventory valuation, GRNI and native GL mapping',payroll:'Payroll and statutory balances or documented no payroll',other:'Other liabilities, tax, accruals and closing adjustments'}
export default function PeriodCloseCentre(){
 const role=roleKey(useApp().user),[periods,setPeriods]=useState<Row[]>([]),[detail,setDetail]=useState<Detail|null>(null)
 const [evidence,setEvidence]=useState<Record<string,string>>({}),[note,setNote]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
 async function task(fn:()=>Promise<void>){setBusy(true);setError('');try{await fn()}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 async function load(){setPeriods((await readBackendPayload<{periods:Row[]}>(root)).periods)}
 async function open(id:string){setDetail(await readBackendPayload<Detail>(root+'/'+id));setEvidence({});setNote('')}
 useEffect(()=>{void task(load)},[])
 const pending=detail?.reviews.find(r=>r.status==='submitted')
 return <section className="fr-document"><h2>Financial Period Closing Centre</h2><p>Independent month-end close using the existing fiscal lock. Automated checks are not proof of all balances: Finance must provide signed reconciliation references, and GM must review actual evidence. No automatic adjustments, reopening or annual consolidation.</p>{error&&<p role="alert" className="fr-error">{error}</p>}
 {!detail?<><button disabled={busy} onClick={()=>void task(load)}>Refresh</button><div className="fr-wide-table"><table><thead><tr>{['Period','Start','End','Status','Action'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{periods.map(p=><tr key={s(p.id)}>{['name','start','end','status'].map(k=><td key={k}>{s(p[k])}</td>)}<td><button disabled={busy} onClick={()=>void task(()=>open(s(p.id)))}>Review</button></td></tr>)}</tbody></table></div></>:<><button disabled={busy} onClick={()=>{setDetail(null);void task(load)}}>Back to periods</button><h3>{s(detail.period.name)} · {s(detail.period.status)}</h3>
 {detail.current&&<><button disabled={busy} onClick={()=>void task(()=>open(s(detail.period.id)))}>Refresh checks</button><div className="fr-wide-table"><table><thead><tr><th>Control</th><th>Status</th><th>Blocking issues</th></tr></thead><tbody>{Object.entries(detail.current.sections).map(([k,v])=><tr key={k}><td>{k}</td><td>{v.blockers.length?'Blocked':'Check passed'}</td><td>{v.blockers.join('; ')||'No automated blocker'}</td></tr>)}</tbody></table></div></>}
 {role==='financial manager'&&detail.current?.can_submit&&!pending&&<form className="fr-action-form" onSubmit={e=>{e.preventDefault();void task(async()=>{await createBackendRecord(root+'/'+s(detail.period.id),{evidence});await open(s(detail.period.id))})}}>{detail.evidence_fields.map(k=><label key={k}>{labels[k]||k}<textarea required minLength={12} maxLength={500} value={evidence[k]||''} onChange={e=>setEvidence(p=>({...p,[k]:e.target.value}))}/></label>)}<button disabled={busy}>Submit close for independent review</button></form>}
 {detail.reviews.map(r=><article key={r.id}><h3>{r.status} · {r.prepared_by}</h3>{Object.entries(r.evidence).map(([k,v])=><p key={k}><strong>{labels[k]||k}:</strong> {v}</p>)}<details><summary>Submitted control snapshot</summary>{Object.entries(r.snapshot.sections).map(([k,v])=><details key={k}><summary>{k}</summary><pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{JSON.stringify(v.evidence,null,2)}</pre></details>)}</details><p>{r.reviewed_by} {r.review_note}</p></article>)}
 {role==='general manager'&&pending&&<section className="fr-action-form"><label>Independent review note<textarea minLength={12} maxLength={500} value={note} onChange={e=>setNote(e.target.value)}/></label>{(['approve','reject'] as const).map(decision=><button key={decision} disabled={busy||note.trim().length<12} onClick={async ()=>{if(decision==='approve'&&!(await confirmAction('Confirm irreversible month-end close?')))return;void task(async()=>{await createBackendRecord(root+'/'+s(detail.period.id)+'/decision',{decision,note});await open(s(detail.period.id))})}}>{decision==='approve'?'Approve and lock month':'Reject for correction'}</button>)}</section>}</>}
 </section>
}
