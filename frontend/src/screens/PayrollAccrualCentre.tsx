import {useEffect,useState} from 'react'
import {useApp} from '../state/AppContext'
import {roleKey} from '../lib/access'
import {readBackendPayload,createBackendRecord,runBackendAction,errorMessage} from '../lib/api'
import type {Row} from '../lib/data'
const root='financial-reports/payroll-accruals'
type Period={id:string;label:string;day:string;totals:Record<string,string>;departments:Row[];credits:Row[]}
type Catalogue={periods:Period[];accruals:Row[];accounts:Row[];notices:string[]}
const str=(v:unknown)=>String(v??'')
const positive=(v:unknown)=>Number(v)>0
export default function PayrollAccrualCentre(){
 const app=useApp(),role=roleKey(app.user)
 const [data,setData]=useState<Catalogue>({periods:[],accruals:[],accounts:[],notices:[]})
 const [period,setPeriod]=useState(''),[dept,setDept]=useState<Record<string,Record<string,string>>>({}),[credits,setCredits]=useState<Record<string,string>>({})
 const [evidence,setEvidence]=useState(''),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('')
 const selected=data.periods.find(p=>p.id===period)
 async function load(){setData(await readBackendPayload<Catalogue>(root))}
 async function task(fn:()=>Promise<void>){setBusy(true);setError('');try{await fn()}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 useEffect(()=>{void task(load)},[])
 function choose(id:string){setPeriod(id);const p=data.periods.find(x=>x.id===id);setDept(Object.fromEntries((p?.departments||[]).map(d=>[str(d.id),{}])));setCredits({});setConfirmed(false)}
 const select=(kind:string,value:string,onChange:(v:string)=>void)=><select required value={value} onChange={e=>onChange(e.target.value)}><option value="">Choose approved ledger account</option>{data.accounts.filter(a=>a.kind===kind).map(a=><option key={str(a.code)} value={str(a.code)}>{str(a.code)} · {str(a.name)}</option>)}</select>
 return <section className="fr-document"><h2>Payroll GL Accruals</h2><p>Prepare one noncash accrual from finalized payroll. Department expenses and recorded deductions are mapped to approved ledger accounts. This does not pay salaries, remit taxes or change payroll calculations. Confirm service charge funding and all deduction classifications before posting.</p>{error&&<p role="alert" className="fr-error">{error}</p>}{data.notices.map(n=><p key={n}>{n}</p>)}
 {role==='financial manager'&&<form className="fr-action-form" onSubmit={e=>{e.preventDefault();if(selected)void task(async()=>{await createBackendRecord(root,{period,mapping:{departments:dept,credits},evidence,confirmed});choose('');setEvidence('');await load()})}}><label>Finalized payroll<select required value={period} onChange={e=>choose(e.target.value)}><option value="">Choose period</option>{data.periods.map(p=><option key={p.id} value={p.id}>{p.label} · {p.day}</option>)}</select></label>
 {selected&&<><p>Gross UGX {selected.totals.gross_pay} · Employer NSSF {selected.totals.nssf_employer} · Net salaries {selected.totals.net_pay}</p><h3>Department expense allocation</h3>{selected.departments.map(d=><div key={str(d.id)}><h4>{str(d.name)}</h4><p>Basic {str(d.basic)} · Overtime {str(d.overtime)} · Other earnings {str(d.allowances)}</p>{(['gross','employer'] as const).filter(k=>positive(d[k])).map(k=><label key={k}>{k==='gross'?'Gross salary expense':'Employer NSSF expense'} · UGX {str(d[k])}{select('expense',dept[str(d.id)]?.[k]||'',v=>setDept(old=>({...old,[str(d.id)]:{...old[str(d.id)],[k]:v}})))}</label>)}</div>)}
 <h3>Statutory, employee and other balances</h3>{selected.credits.map(c=><label key={str(c.key)}>{str(c.key).replace(/_/g,' ')} · UGX {str(c.amount)}{select(str(c.kind),credits[str(c.key)]||'',v=>setCredits(old=>({...old,[str(c.key)]:v})))}</label>)}
 <label>Approved payroll accounting and reconciliation evidence<textarea required minLength={12} maxLength={500} value={evidence} onChange={e=>setEvidence(e.target.value)}/></label><label><input type="checkbox" required checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/> Verified payroll policy, funding, asset recoveries and no prior GL accrual</label><button disabled={busy||!confirmed}>Prepare payroll accrual</button></>}</form>}
 <button disabled={busy} onClick={()=>void task(load)}>Refresh</button><div className="fr-wide-table"><table><thead><tr>{['Period','Gross','Employer NSSF','Net pay','Status','Evidence','Action'].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{data.accruals.map(r=><tr key={str(r.id)}>{['period','gross','employer_nssf','net','status','evidence'].map(k=><td key={k}>{str(r[k])}</td>)}<td>{((role==='general manager'&&r.status==='draft')||(role==='financial manager'&&r.status==='approved'))&&<button disabled={busy} onClick={()=>void task(async()=>{await runBackendAction('financial-reports/journals',str(r.journal),role==='general manager'?'approve':'post');await load()})}>{role==='general manager'?'Independently approve':'Post accrual'}</button>}</td></tr>)}</tbody></table></div>
 </section>
}
