import {useEffect,useMemo,useState} from 'react'
import {createBackendRecord,downloadBackendFile,errorMessage,readBackendPayload,uploadChartWorkbook} from '../lib/api'
import {roleKey} from '../lib/access'
import {useApp} from '../state/AppContext'
const root='financial-reports/chart-centre'
type Group={path:string;name:string;source_code:string;parent?:string}
type Account={id:string;code:string;name:string;kind:string;report_group:string;is_cash:boolean;is_active:boolean;group_path:string}
type ReviewRow={row:number;code:string;name:string;group_path:string;kind:string;report_group:string;is_cash:boolean|null;include:boolean;reason:string;warnings?:string[]}
type Batch={id:string;filename:string;hash:string;status:string;created:string;prepared_by:string;reviewed_by:string;review_note:string;account_count:number;group_count:number;result:Record<string,number>}
type Detail=Batch&{groups:Group[];rows:ReviewRow[];source_rows:ReviewRow[]}
type Catalogue={accounts:Account[];groups:Group[];imports:Batch[]}
const kinds=['asset','liability','equity','revenue','expense']
const editableFields=['code','name','group_path','kind','report_group','is_cash'] as const
const fmt=(s:string)=>s.replace(/_/g,' ')
function changed(a:ReviewRow,b:ReviewRow){return editableFields.some(k=>a[k]!==b[k])}
export default function ChartCentre(){
 const app=useApp(),role=roleKey(app.user),finance=role==='financial manager',manager=role==='general manager'
 const [catalog,setCatalog]=useState<Catalogue>({accounts:[],groups:[],imports:[]})
 const [detail,setDetail]=useState<Detail|null>(null)
 const [rows,setRows]=useState<ReviewRow[]>([])
 const [file,setFile]=useState<File|null>(null)
 const [confirmed,setConfirmed]=useState(false)
 const [note,setNote]=useState('')
 const [search,setSearch]=useState('')
 const [exceptions,setExceptions]=useState(false)
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 const [tab,setTab]=useState<'accounts'|'imports'>('accounts')
 const source=useMemo(()=>new Map(detail?.source_rows.map(r=>[r.row,r])||[]),[detail])
 const counts=useMemo(()=>{const m=new Map<string,number>();rows.filter(r=>r.include&&r.code.trim()).forEach(r=>{const k=r.code.trim().toLowerCase();m.set(k,(m.get(k)||0)+1)});return m},[rows])
 const issues=(r:ReviewRow)=>{
   if(!r.include)return r.reason.trim().length<8?['Document exclusion']:[] 
   const e:string[]=[]
   if(!r.code.trim()||!r.name.trim()||!r.kind||!r.group_path||!r.report_group.trim()||r.is_cash===null)e.push('Required classification missing')
   if((counts.get(r.code.trim().toLowerCase())||0)>1)e.push('Duplicate code')
   if(r.is_cash&&r.kind!=='asset')e.push('Cash must be an asset')
   const original=source.get(r.row)
   if(original&&changed(r,original)&&r.reason.trim().length<8)e.push('Document changes')
   return e
 }
 const bad=rows.filter(r=>issues(r).length).length
 const filtered=rows.filter(r=>(!exceptions||issues(r).length>0||Boolean(source.get(r.row)?.warnings?.length))&&[r.code,r.name,r.group_path,String(r.row)].join(' ').toLowerCase().includes(search.toLowerCase().trim()))
 const accountRows=catalog.accounts.filter(r=>[r.code,r.name,r.group_path,r.kind].join(' ').toLowerCase().includes(search.toLowerCase().trim()))
 const locked=!(detail?.status==='draft'&&finance)
 function applyDetail(d:Detail){setDetail(d);setRows(d.rows);setConfirmed(false);setNote('');setSearch('');setExceptions(false)}
 async function load(){setCatalog(await readBackendPayload<Catalogue>(root))}
 async function task(fn:()=>Promise<void>){if(busy)return;setBusy(true);setError('');setNotice('');try{await fn()}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 useEffect(()=>{void task(load)},[])
 const edit=(number:number,patch:Partial<ReviewRow>)=>{setConfirmed(false);setRows(old=>old.map(r=>r.row===number?{...r,...patch}:r))}
 const open=(b:Batch)=>void task(async()=>applyDetail(await readBackendPayload<Detail>(root+'/imports/'+b.id)))
 const back=()=>{if(detail?.status==='draft'&&!locked&&rows.some(r=>{const a=source.get(r.row);return a&&(changed(r,a)||r.include!==a.include||r.reason!==a.reason)})&&!window.confirm('Discard unsaved review edits?'))return;setDetail(null);setRows([]);setSearch('');setTab('imports');setError('')}
 const submit=()=>void task(async()=>{if(!detail)return;await createBackendRecord(root+'/imports/'+detail.id+'/submit',{rows,confirmed});applyDetail(await readBackendPayload<Detail>(root+'/imports/'+detail.id));await load();setNotice('Submitted for independent General Manager review.')})
 const decide=(action:'approve'|'reject')=>void task(async()=>{if(!detail)return;if(!window.confirm(action==='approve'?'Approve this account-definition import? Existing financial balances will not be changed.':'Reject this import?'))return;await createBackendRecord(root+'/imports/'+detail.id+'/'+action,{note});applyDetail(await readBackendPayload<Detail>(root+'/imports/'+detail.id));await load();setNotice(action==='approve'?'Import approved. Ledger definitions updated; no balances posted.':'Import rejected. No ledger changes.')})
 return <section className="enterprise-workspace tafiti-report-center">
 <header className="tafiti-report-center-header"><div className="tafiti-report-center-heading"><div><h1>Chart of Accounts</h1><p>Property ledger definitions, account hierarchy and independently approved imports.</p></div></div><button type="button" className="hs-button" disabled={busy} onClick={()=>void task(load)}>Refresh</button></header>
 {error&&<p role="alert" className="fr-error" style={{whiteSpace:'pre-wrap'}}>{error}</p>}{notice&&<p role="status">{notice}</p>}
 {detail?<><button className="hs-button" disabled={busy} onClick={back}>← Back to account imports</button><section className="hs-panel"><header className="hs-panel-head"><h2>{detail.filename} · {detail.status}</h2></header><div className="hs-panel-body"><p>{detail.account_count} source ledger rows · {detail.group_count} groups · Prepared by {detail.prepared_by}</p><p>Review classification, account codes and cash-equivalent treatment. Closing balances are intentionally ignored. Existing accounts cannot be overwritten.</p>
 <details><summary>Source hierarchy ({detail.groups.length} groups)</summary><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Group path</th><th>Source group code</th></tr></thead><tbody>{detail.groups.map(g=><tr key={g.path}><td>{g.path}</td><td>{g.source_code||'—'}</td></tr>)}</tbody></table></div></details>
 <div className="fr-controls"><label>Search rows<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Code, name or source row"/></label><label><input type="checkbox" checked={exceptions} onChange={e=>setExceptions(e.target.checked)}/> Show flagged rows</label><span>{bad} unresolved validation issues · {rows.filter(r=>r.include).length} included</span></div>
 <div className="hs-table-wrap" style={{maxHeight:'65vh',overflow:'auto'}}><table className="hs-table" style={{minWidth:1450}}><thead><tr><th>Row / source</th><th>Include</th><th>Ledger code</th><th>Account name</th><th>Group</th><th>Kind</th><th>Statement group</th><th>Cash equivalent</th><th>Review reason / warnings</th></tr></thead><tbody>{filtered.map(r=>{const original=source.get(r.row);return <tr key={r.row}><td>{r.row}<small style={{display:'block',maxWidth:180}}>{original?.code||'No code'} · {original?.name}</small>{original&&changed(r,original)&&<small style={{display:'block'}}>Changed from source</small>}</td><td><input aria-label={'Include row '+r.row} type="checkbox" checked={r.include} disabled={locked||busy} onChange={e=>edit(r.row,{include:e.target.checked})}/></td><td><input aria-label={'Code row '+r.row} style={{width:105}} value={r.code} maxLength={50} disabled={locked||busy||!r.include} onChange={e=>edit(r.row,{code:e.target.value})}/></td><td><input aria-label={'Name row '+r.row} style={{width:210}} value={r.name} maxLength={150} disabled={locked||busy||!r.include} onChange={e=>edit(r.row,{name:e.target.value})}/></td><td><select aria-label={'Group row '+r.row} style={{width:250}} value={r.group_path} disabled={locked||busy||!r.include} onChange={e=>edit(r.row,{group_path:e.target.value,report_group:detail.groups.find(g=>g.path===e.target.value)?.name.slice(0,100)||''})}><option value="">Select group</option>{detail.groups.map(g=><option key={g.path} value={g.path}>{g.path}</option>)}</select></td><td><select aria-label={'Kind row '+r.row} value={r.kind} disabled={locked||busy||!r.include} onChange={e=>edit(r.row,{kind:e.target.value,is_cash:e.target.value==='asset'?r.is_cash:false})}><option value="">Select</option>{kinds.map(k=><option key={k}>{k}</option>)}</select></td><td><input aria-label={'Statement group row '+r.row} style={{width:175}} value={r.report_group} maxLength={100} disabled={locked||busy||!r.include} onChange={e=>edit(r.row,{report_group:e.target.value})}/></td><td><select aria-label={'Cash classification row '+r.row} value={r.is_cash===null?'':r.is_cash?'yes':'no'} disabled={locked||busy||!r.include} onChange={e=>edit(r.row,{is_cash:e.target.value===''?null:e.target.value==='yes'})}><option value="">Review</option><option value="no">No</option><option value="yes">Yes</option></select></td><td><textarea aria-label={'Review reason row '+r.row} style={{width:220}} value={r.reason} maxLength={250} disabled={locked||busy} onChange={e=>edit(r.row,{reason:e.target.value})}/>{original?.warnings?.map(w=><small key={w} style={{display:'block'}}>{w}</small>)}{issues(r).map(w=><small key={w} style={{display:'block',color:'var(--danger,#a33)'}}>{w}</small>)}</td></tr>})}</tbody></table>{!filtered.length&&<p>No matching rows.</p>}</div>
 {!locked&&<div style={{marginTop:16}}><label><input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>setConfirmed(e.target.checked)}/> I reviewed every classification, source discrepancy and cash treatment against approved accounting policy.</label><p>Changes are not saved until submission. No balances or journal entries will be created.</p><button className="hs-button hs-button-primary" disabled={busy||bad>0||!confirmed} onClick={submit}>Submit for approval</button></div>}
 {manager&&detail.status==='submitted'&&<div style={{marginTop:16}}><label>Independent review evidence<textarea value={note} onChange={e=>setNote(e.target.value)} minLength={12} maxLength={500}/></label><button className="hs-button hs-button-primary" disabled={busy||note.trim().length<12} onClick={()=>decide('approve')}>Approve and import</button><button className="hs-button" disabled={busy||note.trim().length<12} onClick={()=>decide('reject')}>Reject import</button></div>}
 {detail.review_note&&<p>Reviewed by {detail.reviewed_by}: {detail.review_note}</p>}
 {detail.status==='approved'&&<p role="status">{Object.entries(detail.result).map(([k,v])=>fmt(k)+': '+v).join(' · ')}</p>}
 </div></section></>:<><div className="posrc-categories"><button className="hs-button" aria-pressed={tab==='accounts'} onClick={()=>{setTab('accounts');setSearch('')}}>Ledger accounts ({catalog.accounts.length})</button><button className="hs-button" aria-pressed={tab==='imports'} onClick={()=>{setTab('imports');setSearch('')}}>Account imports</button></div>
 {tab==='accounts'?<section className="hs-panel"><header className="hs-panel-head"><h2>Ledger account register</h2></header><div className="hs-panel-body"><div className="fr-controls"><label>Search accounts<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Code, name or group"/></label><button className="hs-button" disabled={busy} onClick={()=>void task(()=>downloadBackendFile(root+'/export','chart-of-accounts.xlsx'))}>Export Excel</button>{finance&&<button className="hs-button hs-button-primary" onClick={()=>setTab('imports')}>Import Excel</button>}</div>
 <details><summary>Account hierarchy ({catalog.groups.length})</summary><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Group path</th><th>Source code</th></tr></thead><tbody>{catalog.groups.map(g=><tr key={g.path}><td>{g.path}</td><td>{g.source_code||'—'}</td></tr>)}</tbody></table></div></details>
 <div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Code</th><th>Account</th><th>Kind</th><th>Group</th><th>Statement group</th><th>Cash equivalent</th><th>Status</th></tr></thead><tbody>{accountRows.map(a=><tr key={a.id}><td>{a.code}</td><td>{a.name}</td><td>{a.kind}</td><td>{a.group_path||'Unassigned'}</td><td>{a.report_group}</td><td>{a.is_cash?'Yes':'No'}</td><td>{a.is_active?'Active':'Inactive'}</td></tr>)}</tbody></table>{!accountRows.length&&<p>No matching accounts.</p>}</div><button className="hs-button" onClick={()=>app.navTo('financial-reports','Financial Reports')}>Open Financial Reports / Journal Register</button></div></section>:<section className="hs-panel"><header className="hs-panel-head"><h2>Import and approval register</h2></header><div className="hs-panel-body">{finance&&<form onSubmit={e=>{e.preventDefault();if(file)void task(async()=>{applyDetail(await uploadChartWorkbook<Detail>(file));setFile(null);await load()})}}><p>Upload a single-sheet .xls or .xlsx with Ledger Code, Account Name and Type columns. Group and User Group rows define hierarchy. No closing balances are imported.</p><label>Account workbook<input type="file" accept=".xls,.xlsx" required onChange={e=>setFile(e.target.files?.[0]||null)}/></label><button className="hs-button hs-button-primary" disabled={busy||!file} type="submit">Upload and validate</button></form>}<div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>File</th><th>Created</th><th>Ledgers</th><th>Groups</th><th>Prepared by</th><th>Status</th><th>Action</th></tr></thead><tbody>{catalog.imports.map(b=><tr key={b.id}><td>{b.filename}</td><td>{new Date(b.created).toLocaleString('en-UG')}</td><td>{b.account_count}</td><td>{b.group_count}</td><td>{b.prepared_by}</td><td>{b.status}</td><td><button className="hs-button" disabled={busy} onClick={()=>open(b)}>Review</button></td></tr>)}</tbody></table>{!catalog.imports.length&&<p>No import batches yet.</p>}</div></div></section>}</>}
 </section>
}
