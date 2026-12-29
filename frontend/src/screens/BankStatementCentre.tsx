import {confirmAction} from '../lib/systemDialogs'
import {useEffect,useState} from 'react'
import {useApp} from '../state/AppContext'
import {roleKey} from '../lib/access'
import {readBackendPayload,createBackendRecord,uploadBankStatement,errorMessage} from '../lib/api'
import type {Row} from '../lib/data'
const root='financial-reports/bank-statements'
type Catalogue={accounts:Row[];batches:Row[]}
type Detail={batch:Row;summary:Row;lines:Row[];ledger:Row[];stale:boolean}
const str=(v:unknown)=>String(v??'')
export default function BankStatementCentre(){
 const app=useApp(),role=roleKey(app.user)
 const [catalog,setCatalog]=useState<Catalogue>({accounts:[],batches:[]})
 const [detail,setDetail]=useState<Detail|null>(null)
 const [form,setForm]=useState({account:'',start:'',end:'',opening:'',closing:'',evidence:''})
 const [file,setFile]=useState<File|null>(null)
 const [line,setLine]=useState(''),[entry,setEntry]=useState(''),[note,setNote]=useState('')
 const [busy,setBusy]=useState(false),[error,setError]=useState('')
 async function load(){setCatalog(await readBackendPayload<Catalogue>(root))}
 async function open(id:string){setDetail(await readBackendPayload<Detail>(root+'/'+id));setLine('');setEntry('');setNote('')}
 async function task(fn:()=>Promise<void>){setBusy(true);setError('');try{await fn()}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 useEffect(()=>{void task(load)},[])
 const selected=detail?.lines.find(r=>str(r.id)===line)
 const candidates=(detail?.ledger||[]).filter(r=>str(r.amount)===str(selected?.amount))
 const action=(a:string)=>void task(async()=>{if(!detail)return;await createBackendRecord(root+'/'+str(detail.batch.id)+'/action',{action:a,note,...(['match','unmatch'].includes(a)?{line}:{}),...(a==='match'?{ledger_line:entry}:{})});await load();await open(str(detail.batch.id))})
 return <section className="fr-document"><h2>Bank Statement Reconciliation</h2><p>Import one actual bank statement for an active cash-equivalent ledger. CSV or XLSX, one sheet, exact headers: date, reference, description, amount. Dates ISO YYYY-MM-DD, deposits positive and withdrawals negative, UGX; no formulas. First statement begins after the verified opening date; subsequent statements must be consecutive. No accounting entries are created here.</p>
 {error&&<p role="alert" className="fr-error">{error}</p>}
 {role==='financial manager'&&!detail&&<form className="fr-action-form" onSubmit={e=>{e.preventDefault();if(file)void task(async()=>{const b=await uploadBankStatement<Row>(file,form);setFile(null);await load();await open(str(b.id))})}}>
 <label>Bank ledger<select required value={form.account} onChange={e=>setForm(p=>({...p,account:e.target.value}))}><option value="">Choose account</option>{catalog.accounts.map(a=><option key={str(a.code)} value={str(a.code)}>{str(a.code)} · {str(a.name)}</option>)}</select></label>
 {(['start','end','opening','closing','evidence'] as const).map(k=><label key={k}>{({start:'Statement start',end:'Statement end',opening:'Opening balance UGX',closing:'Closing balance UGX',evidence:'Original bank statement evidence'})[k]}<input required type={k==='start'||k==='end'?'date':k==='opening'||k==='closing'?'number':'text'} step={k==='opening'||k==='closing'?'0.01':undefined} minLength={k==='evidence'?12:undefined} maxLength={k==='evidence'?500:undefined} value={form[k]} onChange={e=>setForm(p=>({...p,[k]:e.target.value}))}/></label>)}
 <label>Statement file<input required type="file" accept=".csv,.xlsx" onChange={e=>setFile(e.target.files?.[0]||null)}/></label><button disabled={busy||!file}>Import statement</button></form>}
 {!detail&&<><button disabled={busy} onClick={()=>void task(load)}>Refresh</button><div className="fr-wide-table"><table><thead><tr>{['Account','From','To','Closing','Status','Action'].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{catalog.batches.map(b=><tr key={str(b.id)}>{['account','start','end','closing','status'].map(k=><td key={k}>{str(b[k])}</td>)}<td><button disabled={busy} onClick={()=>void task(()=>open(str(b.id)))}>Open</button></td></tr>)}</tbody></table></div></>}
 {detail&&<><button disabled={busy} onClick={()=>setDetail(null)}>Back to statements</button><h3>{str(detail.batch.account)} · {str(detail.batch.start)} to {str(detail.batch.end)} · {str(detail.batch.status)}</h3>{detail.stale&&<p role="alert">Confirmed ledger fingerprint changed. Historical reconciliation requires review.</p>}<p>Original evidence: {str(detail.batch.evidence)} · {str(detail.batch.filename)}</p><div className="fr-wide-table"><table><tbody>{Object.entries(detail.summary).map(([k,v])=><tr key={k}><th>{k.replace(/_/g,' ')}</th><td>{str(v)}</td></tr>)}</tbody></table></div>
 <h3>Statement lines</h3><div className="fr-wide-table"><table><thead><tr>{['Date','Reference','Description','Signed amount','Matched GL reference'].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{detail.lines.map(r=><tr key={str(r.id)}>{['date','reference','description','amount','ledger_reference'].map(k=><td key={k}>{str(r[k])}</td>)}</tr>)}</tbody></table></div>
 <h3>Unmatched posted GL movements / outstanding items</h3><div className="fr-wide-table"><table><thead><tr><th>Date</th><th>Journal</th><th>Signed amount</th></tr></thead><tbody>{detail.ledger.map(r=><tr key={str(r.id)}>{['date','reference','amount'].map(k=><td key={k}>{str(r[k])}</td>)}</tr>)}</tbody></table></div>
 {detail.batch.status==='draft'&&<section className="fr-action-form"><label>Evidence / review note<textarea minLength={12} maxLength={500} value={note} onChange={e=>setNote(e.target.value)}/></label>{role==='financial manager'&&<><label>Statement line<select value={line} onChange={e=>{setLine(e.target.value);setEntry('')}}><option value="">Select line</option>{detail.lines.map(r=><option key={str(r.id)} value={str(r.id)}>{str(r.reference)} · {str(r.amount)} {r.ledger_line?'(matched)':''}</option>)}</select></label><label>Equal signed GL entry<select value={entry} onChange={e=>setEntry(e.target.value)}><option value="">Choose match</option>{candidates.map(r=><option key={str(r.id)} value={str(r.id)}>{str(r.date)} · {str(r.reference)} · {str(r.amount)}</option>)}</select></label><button disabled={busy||!line||!entry||!!selected?.ledger_line||note.trim().length<12} onClick={()=>action('match')}>Match line</button><button disabled={busy||!selected?.ledger_line||note.trim().length<12} onClick={()=>action('unmatch')}>Undo draft match</button></>}{role==='general manager'&&<><p>Confirm only after inspecting original references and evidence for all outstanding GL movements. All statement lines must be matched.</p><button disabled={busy||note.trim().length<12||Number(detail.summary.unmatched_bank_count)!==0||Number(detail.summary.difference)!==0} onClick={()=>action('confirm')}>Independently confirm</button><button disabled={busy||note.trim().length<12} onClick={async ()=>{if((await confirmAction('Cancel draft and release its matches?')))action('cancel')}}>Cancel draft</button></>}</section>}</>}
 </section>
}
