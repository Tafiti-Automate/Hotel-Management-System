import {useEffect,useRef,useState,type ReactNode} from 'react'
import {createBackendRecord,readBackendPayload,errorMessage,captureSessionGuard} from '../lib/api'
import {useApp} from '../state/AppContext'
import {canAccessRoute,roleKey} from '../lib/access'
import {OperationalHeader,OperationalMetricGrid,OperationalStatus} from '../components/OperationalWorkspace'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import {Icon} from '../components/Icon'
import {auditMoney as money,auditLabel,financialRows,managementCsv,type NightAuditData,type NightAuditReport,type NightAuditRecord,type AuditRegister} from '../features/shared/nightAuditExperience'
import './front-office-extension.css'
import './night-audit.css'

const root='hospitality-night-audit'
const tabs=[['overview','Overview'],['exceptions','Exceptions'],['revenue','Revenue centres'],['cashier','Cashier shifts'],['folios','Outstanding folios'],['history','Audit history']] as const
type Tab=typeof tabs[number][0]
type ReviewAction='submit'|'review'
function Panel({title,note,children}:{title:string;note?:string;children:ReactNode}){
 return <section className="pms-panel"><header><h2>{title}</h2>{note&&<p>{note}</p>}</header><div className="pms-panel-body">{children}</div></section>
}
function Table({headers,rows,empty='No records in this register.'}:{headers:string[];rows:{key:string;cells:ReactNode[]}[];empty?:string}){
 return rows.length?<div className="pms-table-scroll" tabIndex={0} role="region" aria-label={headers.join(', ')+' table'}><table className="pms-table"><thead><tr>{headers.map(h=><th scope="col" key={h}>{h}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.key}>{r.cells.map((cell,i)=><td key={i} data-label={headers[i]}>{cell}</td>)}</tr>)}</tbody></table></div>:<p className="pms-note">{empty}</p>
}
function RegisterNote<T>({data}:{data:AuditRegister<T>}){
 return <p className="pms-note" role="status">{data.count.toLocaleString('en-UG')} records{data.shown<data.count?' · Showing '+data.shown+'; totals use all source records.':''}</p>
}
function download(report:NightAuditReport,record?:NightAuditRecord){
 const url=URL.createObjectURL(new Blob([managementCsv(report,record)],{type:'text/csv;charset=utf-8'}))
 const a=document.createElement('a');a.href=url;a.download='hotel-night-audit-'+report.business_date+'-'+(record?.status||report.status)+'.csv';a.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}

export default function HotelNightAudit(){
 const app=useApp(),role=roleKey(app.user),finance=role==='financial manager',manager=role==='general manager'
 const [data,setData]=useState<NightAuditData|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [evidence,setEvidence]=useState(''),[note,setNote]=useState(''),[selected,setSelected]=useState<NightAuditRecord|null>(null),[dialog,setDialog]=useState<ReviewAction|null>(null),[tab,setTab]=useState<Tab>('overview')
 const [historical,setHistorical]=useState<NightAuditRecord|null>(null)
 const active=useRef(false),mounted=useRef(true)
 const report=historical?.snapshot||data?.report,advanced=report?.advanced
 const submitted=data?.history.some(r=>r.date===data.report.business_date&&r.status==='submitted')
 async function task(work:()=>Promise<void>){
  if(active.current)return
  active.current=true;setBusy(true);setError('');setNotice('')
  const session=captureSessionGuard()
  try{await work()}catch(e){if(mounted.current&&session())setError(errorMessage(e))}
  finally{active.current=false;if(mounted.current&&session())setBusy(false)}
 }
 async function load(){
  const session=captureSessionGuard()
  const next=await readBackendPayload<NightAuditData>(root)
  if(mounted.current&&session()){setData(next);setHistorical(null)}
 }
 useEffect(()=>{mounted.current=true;void task(load);return()=>{mounted.current=false}},[])
 const link=(route:string,label:string)=>canAccessRoute(app.user,route)?<button className="pms-button" type="button" onClick={()=>app.navTo(route,label)}>{label}</button>:null
 const submit=()=>void task(async()=>{
  if(!data||historical||!data.report.can_submit)return
  const session=captureSessionGuard()
  await createBackendRecord(root,{action:'submit',business_date:data.report.business_date,fingerprint:data.report.fingerprint,evidence:evidence.trim()})
  if(!session()||!mounted.current)return
  setEvidence('');setDialog(null);await load();if(session()&&mounted.current)setNotice('Submitted for independent General Manager review.')
 })
 const decide=(action:'close'|'reject')=>void task(async()=>{
  if(!selected||selected.status!=='submitted')return
  const session=captureSessionGuard()
  await createBackendRecord(root,{action,id:selected.id,note:note.trim()})
  if(!session()||!mounted.current)return
  setSelected(null);setNote('');setDialog(null);await load();if(session()&&mounted.current)setNotice(action==='close'?'Audit date closed. The next sequential date is now available.':'Audit rejected for Finance correction.')
 })
 const closeDialog=()=>{if(busy)return;setDialog(null);setSelected(null);setNote('')}
 const openReview=(row:NightAuditRecord)=>{setSelected(row);setNote('');setDialog('review')}
 const date=data?.date_control
 return <div className="pms-extension axis-night-audit">
  <OperationalHeader area="Front Office / Finance" title="Hotel Night Audit" description="Reconcile the completed hotel business date, resolve exceptions and obtain independent closure." icon="schedule" actions={<>
   {link('front-office-day-close','Night Audit Preparation')}
   <button className="pms-button" disabled={busy} onClick={()=>void task(load)}><Icon name="refresh" size={16}/> Refresh</button>
   {report&&<button className="pms-button" disabled={busy} onClick={()=>download(report,historical||undefined)}><Icon name="download" size={16}/> Management report (CSV)</button>}
  </>}/>
  {error&&<p className="pms-alert pms-error" role="alert">{error}</p>}{notice&&<p className="pms-alert" role="status">{notice}</p>}
  {!report&&<Panel title={busy?'Retrieving verified audit records':'Audit data unavailable'}><p className="pms-note">{busy?'The property-scoped reconciliation is being retrieved.':'Refresh to retry. No totals are shown until the server confirms them.'}</p></Panel>}
  {report&&<>
   {historical?<p className="pms-alert" role="status">Viewing {auditLabel(historical.status)} snapshot for {historical.date}. Current operations are not changed. <button className="pms-button" onClick={()=>setHistorical(null)}>Return to current audit</button></p>:<section className="axis-night-date" aria-label="Business date controls">
    <div><span>Reconciliation date</span><strong>{report.business_date}</strong><OperationalStatus value={submitted?'submitted':report.can_submit?'ready':'pending'} label={submitted?'Awaiting GM review':report.can_submit?'Ready to submit':'Clearance required'}/></div>
    <div><span>Last closed date</span><strong>{date?.last_closed_date||'—'}</strong><small>Independent management sign-off</small></div>
    <div><span>Local transaction date</span><strong>{date?.local_date||'—'}</strong><small>Calendar-based operations remain unchanged</small></div>
    <div><span>Completed dates due</span><strong>{date?.completed_dates_due??'—'}</strong><small>{date?.status==='waiting'?'Next date has not completed':'Only the next sequential date can close'}</small></div>
   </section>}
   <OperationalMetricGrid label="Reconciliation summary" metrics={[
    {label:'Accommodation net (UGX)',value:money(report.accommodation_net)},
    {label:'POS net (UGX)',value:money(report.pos_net)},
    {label:'Guest receivables (UGX)',value:money(report.guest_receivables_at_cutoff)},
    {label:'Blocking exceptions',value:report.blockers.length,tone:report.blockers.length?'danger':'good'},
    {label:'Cash shortages (UGX)',value:money(advanced?.shortage),tone:advanced&&Number(advanced.shortage)>0?'attention':'neutral'},
    {label:'Cash overages (UGX)',value:money(advanced?.overage),tone:advanced&&Number(advanced.overage)>0?'attention':'neutral'},
   ]}/>
   {!historical&&<section className="axis-night-clearance" aria-label="Audit clearance actions"><div><strong>{submitted?'Submitted for review':report.can_submit?'All supported clearance checks passed':'Resolve blocking exceptions before submission'}</strong><p>{submitted?'General Management must independently approve or reject this snapshot.':report.can_submit?'Finance must record reconciliation evidence and submit.':'Review outstanding evidence in the relevant operational workspaces.'}</p></div>
    {finance&&!submitted&&<button className="pms-button pms-primary" disabled={busy||!report.can_submit} onClick={()=>{setEvidence('');setDialog('submit')}}>Submit night audit</button>}
    {submitted&&<button className="pms-button pms-primary" onClick={()=>{const row=data?.history.find(r=>r.date===report.business_date&&r.status==='submitted');if(row)openReview(row)}}>Open submitted review</button>}
    {!report.can_submit&&!submitted&&<button className="pms-button" onClick={()=>setTab('exceptions')}>Review exceptions</button>}
   </section>}
   <div className="pms-tabs axis-night-tabs" role="group" aria-label="Night Audit workspaces">{tabs.map(([id,label])=><button type="button" key={id} className="pms-button" aria-pressed={tab===id} onClick={()=>setTab(id)}>{label}{id==='exceptions'&&<span>{report.blockers.length}</span>}</button>)}</div>
   {tab==='overview'&&<>
    <Panel title="Financial reconciliation" note="Native operational sources and posted internal GL are distinct. Deposits, room-charge transfers and settlements are not additional revenue.">
     <Table headers={['Measure','UGX']} rows={financialRows(report).map(([label,value])=>({key:label,cells:[label,money(value)]}))}/>
    </Panel>
    <Panel title="Guest movements at cutoff" note="Current room labels are not a historical assignment register."><OperationalMetricGrid label="Guest movement totals" metrics={[{label:'Arrivals',value:report.arrivals},{label:'Departures',value:report.departures},{label:'In-house',value:report.inhouse_count},{label:'Posted journals',value:report.posted_journals}]}/>
     <Table headers={['Reservation','Current room']} rows={report.occupancy.map(r=>({key:r.reservation,cells:[r.reservation,r.current_room]}))}/>
    </Panel>
   </>}
   {tab==='exceptions'&&<>
    <Panel title="Clearance checks" note="These are server-enforced blockers, not checkboxes that can be manually overridden.">
     {report.blockers.length?<ul className="axis-night-blockers">{report.blockers.map((b,i)=><li key={i}><Icon name="warning" size={16}/><span>{b}</span></li>)}</ul>:<p className="pms-note">No blocking exceptions in the supported sources.</p>}
     <div className="pms-actions">{link('front-office-day-close','Prepare room nights')}{link('front-desk-reservations','Reservations Desk')}{link('front-office-folios','Guest Folios')}{link('front-office-cashier','Cashier Reconciliation')}{link('financial-reports','Financial Reports')}</div>
    </Panel>
    {advanced&&<>
     <Panel title="Unresolved arrivals, overstays and room-night evidence"><RegisterNote data={advanced.stay_exceptions}/><Table headers={['Reservation','Type','Arrival','Departure','Required review']} rows={advanced.stay_exceptions.rows.map(r=>({key:r.id,cells:[r.reference,auditLabel(r.kind),r.arrival,r.departure,r.reason]}))}/></Panel>
     <Panel title="Unposted journals on or before cutoff"><RegisterNote data={advanced.pending_journals}/><Table headers={['Source reference','Business date','Posting status']} rows={advanced.pending_journals.rows.map(r=>({key:r.id,cells:[r.reference,r.date,<OperationalStatus key={r.id} value={r.status}/>]}))}/></Panel>
    </>}
   </>}
   {tab==='revenue'&&advanced&&<>
    <Panel title="Operational revenue centres" note="Accommodation and native POS outlets; refunds deducted once. Unposted native source amounts remain subject to clearance."><RegisterNote data={advanced.revenue_centres}/><Table headers={['Revenue centre','Gross (UGX)','Net (UGX)','Tax (UGX)','Refunds (UGX)']} rows={advanced.revenue_centres.rows.map(r=>({key:r.id,cells:[r.name,money(r.gross),money(r.net),money(r.tax),money(r.refunds)]}))}/></Panel>
    <Panel title="Posted GL revenue by reporting department" note="Only recorded attributions or reconciled splits are used. Unallocated revenue is explicitly identified; it is not assigned to a department by guesswork."><RegisterNote data={advanced.department_revenue}/><Table headers={['Code','Department','Net revenue (UGX)']} rows={advanced.department_revenue.rows.map(r=>({key:r.code+'-'+r.name,cells:[r.code,r.name,money(r.net)]}))}/><p className="pms-note">Unallocated posted revenue: UGX {money(advanced.unallocated_revenue)}. The internal GL can include sources beyond room and POS revenue.</p></Panel>
   </>}
   {tab==='cashier'&&<>
    <Panel title="Native outlet day-close register"><Table headers={['Outlet','Closure status','Cash sales (UGX)','Cash variance (UGX)']} rows={report.outlets.map(r=>({key:r.id,cells:[r.outlet,<OperationalStatus key={r.id} value={r.status}/>,r.status==='closed'?money(r.cash):'—',r.status==='closed'?money(r.variance):'—']}))} empty="No native POS activity requiring a closure was found for this date."/></Panel>
    {advanced&&<Panel title="Cashier shift reconciliation" note="Physical counts are only displayed when the shift was closed by cutoff. Shortages and overages are not netted against one another."><RegisterNote data={advanced.cashier_shifts}/><Table headers={['Outlet / cashier','Opened','Opening float','Cash sales','Refunds','Advances','Expected','Counted','Variance','Review state']} rows={advanced.cashier_shifts.rows.map(r=>({key:r.id,cells:[<div key={r.id}><strong>{r.outlet}</strong><br/>{r.cashier}</div>,r.opened_at.slice(0,10),money(r.opening_float),money(r.cash_sales),money(r.refunds),money(r.advances),money(r.expected),money(r.counted),money(r.variance),<div key={r.id}><OperationalStatus value={r.status} label={auditLabel(r.status)}/>{r.note&&<p className="pms-note">{r.note}</p>}</div>]}))}/></Panel>}
   </>}
   {tab==='folios'&&advanced&&<Panel title="Outstanding guest folios at cutoff" note="Posted charges less verified payments and deposit applications. An outstanding open guest balance is not automatically an overdue debt; do not close a guest's folio here."><RegisterNote data={advanced.outstanding_folios}/><Table headers={['Reservation','Posted charges (UGX)','Settlements (UGX)','Balance (UGX)','Unapplied advance (UGX)']} rows={advanced.outstanding_folios.rows.map(r=>({key:r.id,cells:[r.reference,money(r.charges),money(r.settlements),money(r.balance),money(r.unapplied_advance)]}))}/>{link('front-office-folios','Open live guest folios')}</Panel>}
   {!advanced&&['revenue','folios','exceptions','cashier'].includes(tab)&&<Panel title="Advanced detail unavailable"><p className="pms-note">This is a historical or older-server snapshot. Advanced evidence was not recorded; missing values are not zero.</p></Panel>}
   {tab==='history'&&<Panel title="Audit review and history" note="Saved reconciliation snapshots remain immutable."><Table headers={['Date','Prepared by','Reviewed by','Status','Action']} rows={(data?.history||[]).map(r=>({key:r.id,cells:[r.date,r.prepared_by,r.closed_by||'—',<OperationalStatus key={r.id} value={r.status}/>,<div key={r.id} className="pms-actions"><button className="pms-button" onClick={()=>{setHistorical(r);setTab('overview')}}>View report</button><button className="pms-button" onClick={()=>openReview(r)}>Review snapshot</button></div>]}))}/></Panel>}
   <p className="pms-note">{report.notice} Closure advances the audit sequence only. It does not approve payments, post journals, shift the operational clock or close the fiscal period.</p>
  </>}
  {dialog==='submit'&&<FrontOfficeDialog title="Submit completed-date reconciliation" subtitle={data?.report.business_date} onClose={closeDialog} busy={busy} footer={<><button className="hs-button" disabled={busy} onClick={closeDialog}>Cancel</button><button className="pms-button pms-primary" disabled={busy||evidence.trim().length<12||!data?.report.can_submit} onClick={submit}>Submit for review</button></>}><p>Confirm all native-source and GL evidence. Submission does not close the date or post any transactions.</p><label className="pms-field">Reconciliation evidence<textarea data-dialog-initial-focus value={evidence} onChange={e=>setEvidence(e.target.value)} minLength={12} maxLength={500} rows={5}/></label>{error&&<p role="alert" className="pms-alert pms-error">{error}</p>}</FrontOfficeDialog>}
  {dialog==='review'&&selected&&<FrontOfficeDialog wide title="Independent night audit review" subtitle={selected.date+' · '+auditLabel(selected.status)} onClose={closeDialog} busy={busy} footer={<><button className="hs-button" disabled={busy} onClick={closeDialog}>Close</button>{manager&&selected.status==='submitted'&&<><button className="pms-button" disabled={busy||note.trim().length<12} onClick={()=>decide('reject')}>Reject for correction</button><button className="pms-button pms-primary" disabled={busy||note.trim().length<12} onClick={()=>decide('close')}>Approve & close date</button></>}</>}>
   <p>Prepared by {selected.prepared_by}</p><p className="pms-note">{selected.evidence}</p><OperationalMetricGrid label="Snapshot totals" metrics={[{label:'Room net (UGX)',value:money(selected.snapshot.accommodation_net)},{label:'POS net (UGX)',value:money(selected.snapshot.pos_net)},{label:'Guest receivables (UGX)',value:money(selected.snapshot.guest_receivables_at_cutoff)},{label:'Shortages (UGX)',value:money(selected.snapshot.advanced?.shortage)},{label:'Overages (UGX)',value:money(selected.snapshot.advanced?.overage)}]}/>
   <button className="pms-button" disabled={busy} onClick={()=>{setHistorical(selected);setDialog(null);setTab('overview')}}>Inspect complete saved report</button>
   {selected.review_note&&<p>Review note: {selected.review_note}</p>}
   {manager&&selected.status==='submitted'&&<><p>The server revalidates the exact snapshot and outstanding blockers. Approving closes only this completed date; no payment or journal is automatically approved.</p><label className="pms-field">Independent management sign-off<textarea data-dialog-initial-focus value={note} onChange={e=>setNote(e.target.value)} minLength={12} maxLength={500} rows={5}/></label></>}
   {error&&<p role="alert" className="pms-alert pms-error">{error}</p>}
  </FrontOfficeDialog>}
 </div>
}
