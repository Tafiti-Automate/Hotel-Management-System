import { useEffect, useState, type ReactNode } from 'react'
import { Icon } from '../components/Icon'
import { canAccessRoute, canViewReport } from '../lib/access'
import { captureSessionGuard, errorMessage, getSessionGeneration, readBackendPayload } from '../lib/api'
import { calendarDateInKampala } from '../lib/operationalSignals'
import { workspaceScope } from '../features/shared/registerContinuity'
import {
  currencyText, defaultIntelligenceFilters, metricText, priceReview, recordedMetric, reportQuery,
  supplierPayload, validateIntelligenceFilters, workflowPayload,
  type Bottleneck, type PriceChange, type QuoteVariance, type ReportFilters, type SpendRow, type SupplierMetrics, type SupplierReport, type WorkflowReport,
} from '../features/shared/procurementIntelligence'
import { useApp } from '../state/AppContext'
import './procurement-intelligence-centre.css'

type Remote<T>={key:string;status:'loading'|'ready'|'error';data?:T;message?:string}
type Column<T>={label:string;cell:(row:T)=>ReactNode}
const route='procurement-intelligence'
const text=(v:unknown)=>typeof v==='string'&&v.trim()?v:'Not recorded'
const displayDate=(v:unknown)=>typeof v==='string'&&/^\d{4}-\d\d-\d\d/.test(v)?v.slice(0,10):'Not recorded'
const pretty=(v:unknown)=>text(typeof v==='string'?v.replace(/_/g,' '):v)
const waitingDays=(v:Bottleneck['waiting_days'])=>recordedMetric(v)===null?'Age not recorded':metricText(v,' days')
const evidence=(row:SupplierMetrics)=>{
  const missing=recordedMetric(row.missing_evidence_receipts),cost=recordedMetric(row.missing_line_costs)
  if(missing===null||cost===null)return 'Evidence coverage not recorded'
  if(missing===0&&cost===0)return 'No missing cost or receipt evidence reported'
  return metricText(missing)+' receipts missing evidence · '+metricText(cost)+' lines missing cost'
}

function Chip({tone='neutral',children}:{tone?:'warn'|'good'|'neutral';children:ReactNode}){
  return <span className={'pi-chip tone-'+tone}>{children}</span>
}
function Empty({children}:{children:ReactNode}){
  return <div className="pi-empty" role="status"><Icon name="inventory_2" size={23}/><div>{children}</div></div>
}
function DataTable<T>({name,rows,columns,empty}:{name:string;rows:T[];columns:Column<T>[];empty:ReactNode}){
  const [page,setPage]=useState(1)
  const pageSize=12,pages=Math.max(1,Math.ceil(rows.length/pageSize)),shownPage=Math.min(page,pages)
  if(!rows.length)return <Empty>{empty}</Empty>
  return <>
    <div className="pi-table-scroll" role="region" aria-label={name+' table; scroll horizontally for more columns'} tabIndex={0}>
      <table aria-label={name}><thead><tr>{columns.map(column=><th key={column.label} scope="col">{column.label}</th>)}</tr></thead>
        <tbody>{rows.slice((shownPage-1)*pageSize,shownPage*pageSize).map((row,i)=><tr key={i}>{columns.map(column=><td key={column.label}>{column.cell(row)}</td>)}</tr>)}</tbody>
      </table>
    </div>
    <div className="pi-pagination">
      <span>{(shownPage-1)*pageSize+1}–{Math.min(shownPage*pageSize,rows.length)} of {rows.length} records</span>
      {pages>1&&<div><button type="button" disabled={shownPage<=1} onClick={()=>setPage(shownPage-1)} aria-label={'Previous '+name+' page'}>Previous</button><span>Page {shownPage} / {pages}</span><button type="button" disabled={shownPage>=pages} onClick={()=>setPage(shownPage+1)} aria-label={'Next '+name+' page'}>Next</button></div>}
    </div>
  </>
}
function SourceStatus({status,message}:{status:'loading'|'error';message?:string}){
  return <div className={'pi-source-message '+(status==='error'?'pi-source-error':'')} role={status==='error'?'alert':'status'}>
    <Icon name={status==='error'?'warning':'hourglass_top'} size={19}/>
    <div><strong>{status==='loading'?'Checking current records…':'Report unavailable'}</strong><p>{status==='loading'?'Loading this part of the analysis.':(message||'Refresh intelligence to try again.')}</p></div>
  </div>
}
function ReportAction({report,label}:{report:string;label:string}){
  const app=useApp()
  if(!canAccessRoute(app.user,'reportview')||!canViewReport(app.user,report))return null
  return <button type="button" className="pi-secondary" onClick={()=>app.openReport(report)}>{label}<Icon name="arrow_forward" size={16}/></button>
}
function Notes({notes,title}:{notes:string[];title:string}){
  if(!notes.length)return null
  return <details className="pi-notes"><summary>{title}</summary><ul>{notes.map((note,i)=><li key={i}>{note}</li>)}</ul></details>
}

const supplierColumns:Column<SupplierMetrics>[]=[
  {label:'Supplier',cell:r=><strong>{text(r.supplier_name)}</strong>},
  {label:'Issued LPOs',cell:r=>metricText(r.issued_orders)},
  {label:'On time',cell:r=><><strong>{metricText(r.delivery_on_time_pct,'%')}</strong><small>{metricText(r.on_time_lines)} of {metricText(r.due_lines)} due lines</small></>},
  {label:'Late / past due',cell:r=>metricText(r.late_or_overdue_lines)},
  {label:'Accepted fill',cell:r=><><strong>{metricText(r.posted_fill_pct,'%')}</strong><small>{currencyText(r.posted_value,r.currency)} accepted</small></>},
  {label:'Rejected value',cell:r=>currencyText(r.rejected_value,r.currency)},
  {label:'Outstanding value',cell:r=>currencyText(r.open_value,r.currency)},
  {label:'Evidence',cell:r=><><small>{metricText(r.no_due_date_lines)} lines without due dates</small><small>{evidence(r)}</small></>},
]
function PriceReviewLabel({row,threshold}:{row:PriceChange|QuoteVariance;threshold:SupplierReport['threshold_pct']}){
  const signal=priceReview(row,threshold)
  return <><strong>{metricText(row.change_pct,'%')}</strong><Chip tone={signal.tone}>{signal.label}</Chip></>
}
function SupplierPerformance({report}:{report:SupplierReport}){
  return <>
    <p className="pi-explainer">On-time delivery uses recorded physical arrival by a known due date. Accepted fill is based on posted receipt evidence; rejected quantities remain separate.</p>
    <DataTable name="Supplier delivery performance" rows={report.suppliers} columns={supplierColumns} empty="No issued LPO supplier performance evidence was found for this period. This does not establish that deliveries are on time."/>
    <Notes title="How supplier performance is measured" notes={report.notes}/>
  </>
}
function PriceVariance({report}:{report:SupplierReport}){
  const threshold=report.threshold_pct
  const historical:Column<PriceChange>[]=[
    {label:'Supplier / article',cell:r=><><strong>{text(r.supplier_name)}</strong><small>{text(r.item_name)} · {text(r.base_unit)}</small></>},
    {label:'Prior issued LPO',cell:r=><><strong>{currencyText(r.previous_unit_price,r.currency)}</strong><small>{text(r.previous_order_number)} · {displayDate(r.previous_date)}</small></>},
    {label:'Latest issued LPO',cell:r=><><strong>{currencyText(r.latest_unit_price,r.currency)}</strong><small>{text(r.latest_order_number)} · {displayDate(r.latest_date)}</small></>},
    {label:'Change',cell:r=><PriceReviewLabel row={r} threshold={threshold}/>},
  ]
  const quotes:Column<QuoteVariance>[]=[
    {label:'Quote / allocation',cell:r=><><strong>{text(r.reference)}</strong><small>{pretty(r.source_type)}</small></>},
    {label:'Supplier / article',cell:r=><><strong>{text(r.supplier_name)}</strong><small>{text(r.item_name)} · {text(r.base_unit)}</small></>},
    {label:'Quoted base-unit price',cell:r=>currencyText(r.quoted_unit_price,r.currency)},
    {label:'Comparable issued LPO',cell:r=><><strong>{currencyText(r.baseline_unit_price,r.currency)}</strong><small>{text(r.baseline_order_number)}</small></>},
    {label:'Change',cell:r=><PriceReviewLabel row={r} threshold={threshold}/>},
    {label:'Evidence',cell:r=><><strong>{pretty(r.evidence_status)}</strong>{r.note&&<small>{r.note}</small>}</>},
  ]
  return <>
    <div className="pi-disclaimer"><Icon name="info" size={18}/><p>Advisory increase threshold: <strong>{metricText(threshold,'%')}</strong>. Compare the same supplier, item, currency and base unit with recorded earlier issued LPOs. A flagged price is a reason to review, not a purchase instruction or evidence of misconduct.</p></div>
    <h3>Current quotations and allocations</h3>
    <DataTable name="Quotation variance" rows={report.quote_variances} columns={quotes} empty="No current quotation or allocation evidence was returned for the selected period. Missing comparable prices are not treated as zero."/>
    <h3>Issued LPO price changes</h3>
    <DataTable name="Issued LPO price changes" rows={report.price_changes} columns={historical} empty="No comparable changed issued LPO prices were found. This does not establish stable prices."/>
    <p className="pi-explainer">{metricText(report.summary.comparable_price_pairs)} comparable price pairs · {metricText(report.summary.no_prior_price_snapshot)} without earlier snapshot.</p>
  </>
}
const backlogColumns:Column<Bottleneck>[]=[
  {label:'Reference',cell:r=><strong>{text(r.reference)}</strong>},
  {label:'Pending stage',cell:r=>pretty(r.stage)},
  {label:'Owner / role',cell:r=>text(r.owner)},
  {label:'Recorded waiting time',cell:r=><><strong>{waitingDays(r.waiting_days)}</strong><small>Since {displayDate(r.waiting_since)}</small></>},
  {label:'Recorded due date',cell:r=><><strong>{displayDate(r.due_date)}</strong>{r.past_due===true&&<Chip tone="warn">Past due</Chip>}{!r.due_date&&<small>No recorded deadline</small>}</>},
  {label:'Next action',cell:r=>text(r.detail)},
]
function Bottlenecks({report}:{report:WorkflowReport}){
  return <>
    <p className="pi-explainer">Current open records as of <strong>{displayDate(report.as_of)}</strong>, independently of the selected historical period. Waiting age reflects recorded events. A passed deadline is shown only when an actual due date exists, not an assumed approval SLA.</p>
    <DataTable name="Current procurement bottlenecks" rows={report.bottlenecks} columns={backlogColumns} empty="No outstanding bottlenecks were returned in your current authorised work queue."/>
  </>
}
type SpendGroup='by_department'|'by_supplier'|'by_period'
const spendGroups:[SpendGroup,string][]=[['by_department','Department'],['by_supplier','Supplier'],['by_period','Month']]
function Spend({report}:{report:WorkflowReport}){
  const [group,setGroup]=useState<SpendGroup>('by_department')
  const columns:Column<SpendRow>[]=[
    {label:spendGroups.find(g=>g[0]===group)?.[1]||'Group',cell:r=><strong>{text(r.label)}</strong>},
    {label:'Currency',cell:r=>text(r.currency)},
    {label:'Issued ex-VAT commitment',cell:r=>currencyText(r.amount,r.currency)},
    {label:'Priced LPO lines',cell:r=>metricText(r.lines)},
  ]
  return <>
    <p className="pi-explainer">Approved issued LPO commitments at recorded costs, exclusive of VAT. These are not supplier invoices, cash payments or accounts payable. Different currencies are never added together.</p>
    {report.spend.by_currency.length>0&&<div className="pi-currency-strip" aria-label="Commitments by currency">{report.spend.by_currency.map((row,i)=><div key={text(row.currency)+'-'+i}><small>{text(row.currency)}</small><strong>{currencyText(row.amount,row.currency)}</strong><span>{metricText(row.lines)} priced lines</span></div>)}</div>}
    <div className="pi-group-control" role="group" aria-label="Group purchasing commitments">{spendGroups.map(([key,label])=><button type="button" key={key} aria-pressed={group===key} onClick={()=>setGroup(key)}>{label}</button>)}</div>
    <DataTable key={group} name={'Purchasing commitments by '+group.slice(3)} rows={report.spend[group]} columns={columns} empty="No priced issued LPO commitments were returned for the selected period."/>
    <div className="pi-evidence-counts" aria-label="Purchasing commitment evidence coverage"><span>Missing cost evidence <strong>{metricText(report.spend.missing_line_costs)}</strong></span><span>Missing currency <strong>{metricText(report.spend.missing_currency_lines)}</strong></span><span>Unknown department <strong>{metricText(report.spend.unknown_department_lines)}</strong></span><span>Excluded unconfirmed lines <strong>{metricText(report.spend.excluded_unconfirmed_lines)}</strong></span></div>
    <p className="pi-explainer">Missing costs and currencies are not estimated. Unconfirmed lines are excluded; unknown departments remain explicitly labelled in the report.</p>
    <Notes notes={report.notes} title="How workflow and commitments are measured"/>
  </>
}
function Section({id,title,subtitle,icon,action,children}:{id:string;title:string;subtitle:string;icon:string;action?:ReactNode;children:ReactNode}){
  return <section id={id} className="pi-section" aria-labelledby={id+'-heading'}>
    <header><span className="pi-section-icon"><Icon name={icon} size={22}/></span><div><h2 id={id+'-heading'}>{title}</h2><p>{subtitle}</p></div>{action}</header>
    {children}
  </section>
}

export default function ProcurementIntelligenceCentre(){
  const app=useApp()
  if(!canAccessRoute(app.user,route))return <section className="mc-access-denied" role="alert"><h2>Access restricted</h2><p>Your authenticated employee role and assigned property do not permit this workspace.</p></section>
  const scope=JSON.stringify([workspaceScope(getSessionGeneration(),app.user,app.currentBranch,route),app.user.tenantId,app.user.deploymentProfile,app.user.industryModules])
  if(app.currentBranch&&app.user.branchName&&app.currentBranch!==app.user.branchName)return <section className="mc-access-denied" role="alert"><h2>Choose your assigned property</h2><p>Procurement intelligence is restricted to your assigned property. Switch back to {app.user.branchName} to continue.</p></section>
  return <ScopedIntelligence key={scope}/>
}
function ScopedIntelligence(){
  const app=useApp()
  const today=calendarDateInKampala()
  const [draft,setDraft]=useState(()=>defaultIntelligenceFilters(today))
  const [applied,setApplied]=useState<ReportFilters>(draft)
  const [revision,setRevision]=useState(0)
  const [validation,setValidation]=useState('')
  const key=JSON.stringify([applied,revision])
  const [supplier,setSupplier]=useState<Remote<SupplierReport>>({key:'',status:'loading'})
  const [workflow,setWorkflow]=useState<Remote<WorkflowReport>>({key:'',status:'loading'})
  const supplierState:Remote<SupplierReport>=supplier.key===key?supplier:{key,status:'loading'}
  const workflowState:Remote<WorkflowReport>=workflow.key===key?workflow:{key,status:'loading'}
  useEffect(()=>{
    let active=true
    const stillSession=captureSessionGuard()
    const current=()=>active&&stillSession()
    const scopedError=(e:unknown)=>errorMessage(e)
    readBackendPayload<unknown>('reports/procurement-intelligence/suppliers/?'+reportQuery(applied,true))
      .then(raw=>{const data=supplierPayload(raw,applied);if(current())setSupplier({key,status:'ready',data})})
      .catch(e=>{if(current())setSupplier({key,status:'error',message:scopedError(e)})})
    readBackendPayload<unknown>('reports/procurement-intelligence/workflow/?'+reportQuery(applied))
      .then(raw=>{const data=workflowPayload(raw,applied);if(current())setWorkflow({key,status:'ready',data})})
      .catch(e=>{if(current())setWorkflow({key,status:'error',message:scopedError(e)})})
    return ()=>{active=false}
  },[key,applied])

  const supplierData=supplierState.status==='ready'?supplierState.data:undefined
  const workflowData=workflowState.status==='ready'?workflowState.data:undefined
  const supplierCount=supplierData&&supplierData.suppliers.every(row=>row.supplier_id)?new Set(supplierData.suppliers.map(row=>row.supplier_id)).size:null
  const priceCount=supplierData?[
    ...supplierData.quote_variances,...supplierData.price_changes,
  ].filter(row=>priceReview(row,supplierData.threshold_pct).tone==='warn').length:null
  const pendingCount=workflowData?workflowData.bottlenecks.length:null
  const lateCount=workflowData?workflowData.bottlenecks.filter(row=>row.past_due===true).length:null
  const apply=()=>{
    const error=validateIntelligenceFilters(draft,today)
    setValidation(error||'')
    if(error)return
    setApplied({...draft,threshold:draft.threshold.trim()})
    setRevision(r=>r+1)
  }
  const loading=supplierState.status==='loading'||workflowState.status==='loading'
  const errors=supplierState.status==='error'||workflowState.status==='error'
  const supplierFallback=()=> <SourceStatus status={supplierState.status==='error'?'error':'loading'} message={supplierState.message}/>
  const workflowFallback=()=> <SourceStatus status={workflowState.status==='error'?'error':'loading'} message={workflowState.message}/>
  return <div className="enterprise-workspace procurement-intelligence-centre">
    <header className="pi-hero"><div className="pi-hero-title"><span className="pi-hero-icon"><Icon name="monitoring" size={28}/></span><div><p>PROCUREMENT INSIGHTS</p><h1>Procurement Intelligence Centre</h1><p>Supplier reliability, price movements, pending approvals and purchasing commitments.</p></div></div>
      <div className="pi-hero-context"><Chip tone={errors?'warn':'neutral'}>{loading?'Checking records':errors?'Some reports unavailable':'Read-only analysis'}</Chip><span>Assigned property: <strong>{app.user.branchName||'Current assigned property'}</strong></span></div>
    </header>
    <form className="pi-filters" onSubmit={event=>{event.preventDefault();apply()}} noValidate>
      <div><label htmlFor="pi-from">From date</label><input id="pi-from" type="date" max={today} value={draft.dateFrom} onChange={e=>setDraft(d=>({...d,dateFrom:e.target.value}))}/></div>
      <div><label htmlFor="pi-to">To date</label><input id="pi-to" type="date" max={today} value={draft.dateTo} onChange={e=>setDraft(d=>({...d,dateTo:e.target.value}))}/></div>
      <div><label htmlFor="pi-threshold">Price increase threshold (%)</label><input id="pi-threshold" type="number" inputMode="decimal" min="0" max="100" step="0.01" value={draft.threshold} onChange={e=>setDraft(d=>({...d,threshold:e.target.value}))}/></div>
      <button className="pi-primary" type="submit">Apply filters<Icon name="arrow_forward" size={17}/></button>
      <button className="pi-secondary" type="button" onClick={()=>setRevision(r=>r+1)} disabled={loading}><Icon name="refresh" size={17}/>Refresh intelligence</button>
      {validation&&<p role="alert" className="pi-filter-error">{validation}</p>}
      <p className="pi-active-period">Showing {applied.dateFrom} to {applied.dateTo}; current pending work is a separate live snapshot. Edits to the filters apply when you select Apply filters.</p>
    </form>
    <div className="pi-kpis" aria-label="Procurement intelligence summary">
      <a href="#pi-suppliers"><span><Icon name="local_shipping" size={21}/>Suppliers with issued orders</span><strong>{supplierCount??'—'}</strong><small>Selected period</small></a>
      <a href="#pi-prices"><span><Icon name="trending_up" size={21}/>Price comparisons to review</span><strong>{priceCount??'—'}</strong><small>{applied.threshold}% advisory threshold</small></a>
      <a href="#pi-bottlenecks"><span><Icon name="schedule" size={21}/>Pending work records</span><strong>{pendingCount??'—'}</strong><small>{lateCount===null?'Current backlog':lateCount+' with recorded past due dates'}</small></a>
      <a href="#pi-spend"><span><Icon name="account_balance_wallet" size={21}/>Commitment currencies</span><strong>{workflowData?workflowData.spend.by_currency.length:'—'}</strong><small>Separate ex-VAT totals</small></a>
    </div>
    <Section id="pi-suppliers" title="Supplier performance" subtitle="Reliability and accepted receipt evidence" icon="local_shipping" action={<ReportAction report="supplierDeliveryPerformance" label="Delivery report"/>}>
      {supplierData?<SupplierPerformance key={key} report={supplierData}/>:supplierFallback()}
    </Section>
    <Section id="pi-prices" title="Price variance" subtitle="Review changes against comparable earlier issued LPOs" icon="trending_up" action={<ReportAction report="supplierOrderPriceTrend" label="Price trend report"/>}>
      {supplierData?<PriceVariance key={key} report={supplierData}/>:supplierFallback()}
    </Section>
    <Section id="pi-bottlenecks" title="Current bottlenecks" subtitle="Open approvals, sourcing and deliveries with recorded waiting time" icon="schedule" action={<ReportAction report="pendingActions" label="Pending actions report"/>}>
      {workflowData?<Bottlenecks key={key} report={workflowData}/>:workflowFallback()}
    </Section>
    <Section id="pi-spend" title="Purchasing commitments" subtitle="Issued LPO value by department, supplier and period" icon="account_balance_wallet" action={<ReportAction report="purchaseOrders" label="Purchase orders report"/>}>
      {workflowData?<Spend key={key} report={workflowData}/>:workflowFallback()}
    </Section>
    <div className="pi-footer"><Icon name="verified_user" size={18}/>Advice only. All requisition, purchase, receiving and approval controls remain unchanged.</div>
  </div>
}
