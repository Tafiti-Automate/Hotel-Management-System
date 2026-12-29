import { RowAction } from '../components/RowAction'
import {confirmAction, promptAction} from '../lib/systemDialogs'
import { OperationalHeader } from '../components/OperationalWorkspace'
import { Fragment, useState } from 'react'
import { Icon } from '../components/Icon'
import { getSessionGeneration } from '../lib/api'
import { workspaceScope } from '../features/shared/registerContinuity'
import RegisterPager from '../components/RegisterPager'
import { registerPage, formatFinancialAmount, isFinancialAmountColumn } from '../features/shared/transactionWorkspace'

import DetailedPOSSalesReport from './DetailedPOSSalesReport'
import BankStatementCentre from './BankStatementCentre'
import PayrollAccrualCentre from './PayrollAccrualCentre'
import PeriodCloseCentre from './PeriodCloseCentre'
import EventFinanceCentre from './EventFinanceCentre'
import { readBackendPayload, readBackendRecords, createBackendRecord, runBackendAction, errorMessage, downloadHotelProfitability } from '../lib/api'
import { useApp } from '../state/AppContext'
import { roleKey } from '../lib/access'
import {hasIndustryModule,hotelFinanceSections,isRetailWorkspace} from '../lib/industryModules'
import type { Row } from '../lib/data'
import { isProfitabilityReport, profitabilityPeriod, reportingToday } from '../features/shared/profitabilityPeriod'

const root = 'financial-reports'
const sections = [
  ['profit_and_loss', 'Profit and Loss Statement'],
  ['hotel_profitability','Hotel Profitability · MTD / YTD'],
  ['hotel_department_profitability','Detailed Departmental Profitability'],
  ['department_performance','Department Performance & Payroll Coverage'],
  ['hotel_budgets','Monthly Profitability Budgets'],
  ['room_statistics','Daily Room Statistics'],
  ['balance_sheet', 'Balance Sheet'],
  ['cash_flow_indirect', 'Cash Flow Statement (indirect)'],
  ['cash_flow', 'Cash Flow Statement (direct classification)'],
  ['pos_summary', 'POS Operations Summary'],
  ['pos_sales', 'Detailed P.O.S Sales'],
  ['pos_detailed', 'Detailed POS Order Lines'],
  ['pos_kot', 'Kitchen Order Ticket Progress'],
  ['trial_balance', 'Trial Balance · Daily Movements'],
  ['department_journal', 'Journal by Department Code'],
  ['accounts', 'Chart of Accounts'],
  ['journals', 'Journal Register'],
  ['reconciliations', 'Financial Reconciliation'],
  ['customer_receivables','Customer Receivables & Charge Age'],
  ['customer_credit_receipts','Customer Credit & Event Receipts'],
  ['supplier_balances','Supplier Outstanding Balances'],
  ['bank_statements','Bank Statement Reconciliation'],
  ['payroll_accruals','Payroll GL Accruals'],
  ['period_close','Financial Period Closing Centre'],
  ['event_finance','Event Advances & Settlement'],
  ['electronic_evidence', 'POS Electronic Payment Evidence'],
  ['pos_authorizations', 'POS Settlement Authorizations'],
  ['cash_reversals','POS Returns / Reversed Sale'],
  ['item_returns','Item Return Approval'],
  ['deposits','Reservation Deposits'],
  ['day_close','Close Day / Cashier Handover'],
  ['fixed_assets', 'Fixed Assets Depreciation Schedule'],
  ['asset_register', 'Fixed Asset Register'],
  ['asset_reconciliation', 'Fixed Asset Reconciliation'],
  ['asset_receipt_evidence', 'Received Asset Evidence'],
  ['asset_disposals','Fixed Asset Disposals'],
]
const reportGroups = [
  ['Financial statements', ['profit_and_loss','balance_sheet','cash_flow_indirect','cash_flow']],
  ['Hotel performance', ['hotel_profitability','hotel_department_profitability','department_performance','hotel_budgets','room_statistics']],
  ['General ledger', ['trial_balance','department_journal','accounts','journals','reconciliations','customer_receivables','customer_credit_receipts','supplier_balances','bank_statements','payroll_accruals','period_close','event_finance']],
  ['Revenue & settlement', ['pos_summary','pos_sales','pos_detailed','pos_kot','electronic_evidence','pos_authorizations','cash_reversals','item_returns','deposits','day_close']],
  ['Fixed assets', ['fixed_assets','asset_register','asset_reconciliation','asset_receipt_evidence','asset_disposals']],
] as const
const assetCategories = [["land","Land & Lease","0"],["building","Buildings","4"],["computers","Computers","20"],["furniture","Furniture","20"],["gym","Gym Equipment","5"],["vehicles","Vehicles","20"],["others","Others","20"],["generators","Generators","10"],["laundry","Laundry Equipment","10"],["kitchen","Kitchen Appliances","10"],["refrigeration","Refrigeration & ACs","10"],["machinery","Machinery","10"],["telephone","Telephones & Mobile Sets","10"],["playground","Playground Equipment","10"],["office","Office Equipment","10"]] as const
const assetSections = ['fixed_assets', 'asset_register', 'asset_reconciliation']
const posSections: Record<string, string> = {pos_summary: 'summary', pos_detailed: 'detailed', pos_kot: 'kot'}
const today = () => new Date().toISOString().slice(0, 10)

const display = formatFinancialAmount

function StatementPreview({ section, rows, start, end }: { section: string; rows: Row[]; start: string; end: string }) {
  const titles: Record<string, string> = {
    profit_and_loss: 'PROFIT OR LOSS', balance_sheet: 'BALANCE SHEET',
    cash_flow_indirect: 'CASH FLOW STATEMENT', cash_flow: 'CASH FLOW STATEMENT',
  }
  if (!(section in titles) || !rows.length) return null
  const split = (section === 'balance_sheet' || section === 'profit_and_loss')
    ? rows.reduce<Record<string, Row[]>>((groups, row) => {
      const name = String(row.group || 'Result').replace(/_/g, ' ')
      ;(groups[name] ||= []).push(row)
      return groups
    }, {}) : { 'Cash flow': rows }
  return <article className="fr-document fr-statement-preview" aria-label={titles[section]}>
    <header><h2>{titles[section]}</h2><p>FOR THE PERIOD {start} TO {end} · UGX</p></header>
    {Object.entries(split).map(([group, groupRows]) => <section key={group} className="fr-statement-group">
      {Object.keys(split).length > 1 && <h3>{group}</h3>}
      <table><tbody>{groupRows.map((row, index) => <tr key={`${String(row.label)}-${index}`} className={/total|profit|cash reconciliation|difference/i.test(String(row.label)) ? 'is-total' : ''}>
        <td>{String(row.label || '').replace(/_/g, ' ')}</td><td>{display(row.amount)}</td>
      </tr>)}</tbody></table>
    </section>)}
  </article>
}

function HotelProfitabilityPreview({rows,end,department=false}:{rows:Row[];end:string;department?:boolean}) {
  if(!rows.length)return null
  const periods=['mtd_actual','mtd_budget','mtd_ly_actual','ytd_actual','ytd_budget','ytd_ly_actual']
  const shown=(v:unknown)=>v===null||v===undefined?'—':display(v)
  return <article className="fr-document fr-hotel-profitability"><header><h2>{department?'DEPARTMENTAL PROFITABILITY — CLIENT FORMAT':'FINANCIAL REPORTING — PROFITABILITY STATEMENT'}</h2><p>CURRENT PERIOD ENDING {end} · UGX · CLIENT FORMAT SUMMARY</p></header><div className="fr-wide-table"><table><thead><tr><th colSpan={6}>MONTH TO DATE</th><th rowSpan={2}>Description</th><th colSpan={6}>YEAR TO DATE</th></tr><tr>{[0,1].map(side=>['ACTUAL','%','BUDGET','%','LY ACTUAL','%'].map((label,i)=><th key={side+'-'+i}>{label}</th>))}</tr></thead><tbody>{rows.map(row=><tr key={String(row.source_row)} className={row.kind==='heading'?'fr-profit-heading':row.kind==='total'?'is-total':''}>{periods.slice(0,3).map(key=><Fragment key={key}><td>{shown(row[key])}</td><td>{shown(row[key+'_pct'])}</td></Fragment>)}<th>{String(row.label)}</th>{periods.slice(3).map(key=><Fragment key={key}><td>{shown(row[key])}</td><td>{shown(row[key+'_pct'])}</td></Fragment>)}</tr>)}</tbody></table></div><p>— = unavailable or not applicable. Actuals are posted internal ledger values, not certified financial statements.</p></article>
}

function AssetSchedule({ rows, start, end }: { rows: Row[]; start: string; end: string }) {
  if (!rows.length) return null
  const metrics: Array<[string, string]> = [
    ['Opening / gross cost', 'gross_cost'], ['Depreciation brought forward', 'depreciation_brought_forward'],
    ['Depreciation current period', 'current_depreciation'], ['Accumulated depreciation', 'accumulated_depreciation'],
    ['Net book value', 'net_book_value'], ['Cost derecognised in period','cost_removed_in_period'], ['Accumulated depreciation removed','accumulated_removed_in_period'],
  ]
  return <article className="fr-document fr-asset-schedule" aria-label="Fixed assets depreciation schedule">
    <header><h2>FIXED ASSETS DEPRECIATION SCHEDULE</h2><p>{start} TO {end} · UGX · POSTED OPENING, ACQUISITIONS AND DEPRECIATION</p></header>
    <div className="fr-wide-table"><table><thead><tr><th>Schedule</th>{rows.map(row => <th key={String(row.category)}>{String(row.category)}</th>)}</tr></thead>
      <tbody>{metrics.map(([label, key]) => <tr key={key} className={key === 'net_book_value' ? 'is-total' : ''}><th>{label}</th>{rows.map(row => <td key={String(row.category)}>{display(row[key])}</td>)}</tr>)}</tbody>
    </table></div>
  </article>
}

export default function FinancialReports(){
  const app=useApp()
  return <ScopedFinancialReports key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'financial-reports')}/>
}
function ScopedFinancialReports() {
  const app = useApp()
  const role = roleKey(app.user)
  const retailWorkspace = isRetailWorkspace(app.user)
  const groupLabel=(group:string)=>retailWorkspace&&group==='Hotel performance'?'Retail performance':group
  const reportLabel=(key:string,label:string)=>retailWorkspace&&key==='department_performance'?'Retail financial performance & payroll coverage':label
  const [section, setSection] = useState('profit_and_loss')
  const [taxCodes,setTaxCodes]=useState<string[]>([])
  const [deptForm,setDeptForm]=useState({code:'',name:'',evidence:''})
  const [shared,setShared]=useState({line:'',basis:'percentage',unit:'',evidence:''})
  const [shares,setShares]=useState([{department:'',weight:''},{department:'',weight:''}])
  const [deptMapping,setDeptMapping]=useState({department:'',outlet:'',payroll_department:'',effective_date:reportingToday(),evidence:''})
  const [deptId,setDeptId]=useState(''),[deptLines,setDeptLines]=useState<string[]>([]),[deptEvidence,setDeptEvidence]=useState('')
  const [start, setStart] = useState(() => today().slice(0, 8) + '01')
  const [end, setEnd] = useState(today)
  const [data, setData] = useState<Record<string, Row[]>>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [loadedAt,setLoadedAt]=useState<number|null>(null)
  const [tablePage,setTablePage]=useState(1)
  const [roomStats,setRoomStats]=useState({business_date:'',available:'',occupied:'',paid:'',room_revenue:'',exchange_rate:'',evidence:''})
  const [budgetValues,setBudgetValues]=useState<Record<string,string>>({})
  const [budgetEvidence,setBudgetEvidence]=useState('')
  const [acquisition,setAcquisition]=useState({receipt_id:'',tag:'',category:'others',in_service_date:today(),location:'',serial_number:'',residual_value:'0',annual_rate:'',cost_account:'',accumulated_account:'',expense_account:'',offset_account:'',evidence:'',confirm_unposted:false})
  const [disposal,setDisposal]=useState({asset:'',method:'write_off',disposal_date:'',receipt_journal:'',clearing_account:'',result_account:'',evidence:'',confirmed:false})
  const [asset, setAsset] = useState({tag:'', name:'', category:'land', opening_date:'', cost:'', opening_depreciation:'0', residual_value:'0', annual_rate:'0', cost_account:'', accumulated_account:'', expense_account:'', evidence:''})
  const [authorization,setAuthorization]=useState({method:'event_charge',label:'',outlet:'',customer_id:'',account_code:'',funding_journal_id:'',limit:'',starts_on:today(),ends_on:today(),evidence:''})
  const [creditReceipt,setCreditReceipt]=useState({charge:'',amount:'',reference:'',bank_account:'',evidence:'',verified:false})
  const [recon, setRecon] = useState({account_code:'',as_of:today(),source_type:'bank',source_balance:'',evidence:''})
  const [account, setAccount] = useState({ code: '', name: '', kind: 'asset', report_group: '', is_cash: false })
  const [journal, setJournal] = useState({ source_key: '', business_date: today(), evidence: '', is_opening: false, cash_activity: '' })
  const [lines, setLines] = useState([{ account: '', debit: '0', credit: '0' }, { account: '', debit: '0', credit: '0' }])
  const profitability = isProfitabilityReport(section)
  const selectedPeriod = profitability ? profitabilityPeriod(end) : null
  async function refresh(reportSection = section, reportStart = start, reportEnd = end) {
    const section = reportSection, start = reportStart, end = reportEnd
    setError('');setLoadedAt(null);setTablePage(1)
    const period = isProfitabilityReport(section) ? profitabilityPeriod(end) : null
    if (isProfitabilityReport(section) && !period) { setData({}); setError('Select a valid reporting date no later than today.'); return }
    setBusy(true)
    setData({})
    try {
      if (section === 'accounts' || section === 'journals') {
        const records = await readBackendRecords(root + '/' + section)
        setData({ [section]: records })
      } else if(section==='trial_balance'||section==='department_journal') {
        const q=new URLSearchParams({start,end})
        if(section==='trial_balance')taxCodes.forEach(code=>q.append('tax_account',code))
        setData(await readBackendPayload(root+'/'+(section==='trial_balance'?'daily-trial-balance':'department-journal')+'?'+q.toString()))
        setDeptLines([])
      } else if(section==='room_statistics') {
        setData(await readBackendPayload(root+'/room-statistics?start='+encodeURIComponent(start)+'&end='+encodeURIComponent(end)))
      } else if(section==='department_performance') {
        setData(await readBackendPayload(root+'/department-performance?'+new URLSearchParams({start,end}).toString()))
      } else if(section==='hotel_budgets') {
        const result=await readBackendPayload(root+'/hotel-budgets?month='+encodeURIComponent(start.slice(0,7)+'-01'))
        setData(result);setBudgetValues({});setBudgetEvidence('')
      } else if(period) {
        setData(await readBackendPayload(root+'/hotel-profitability?'+new URLSearchParams({start:period.start,end:period.end}).toString()))
      } else if (section in posSections) {
        setData({[section]: await readBackendRecords(root + '/pos-reports?start=' + encodeURIComponent(start) + '&end=' + encodeURIComponent(end) + '&type=' + posSections[section])})
      } else if(section==='day_close') {
        setData({day_close:await readBackendRecords(root+'/day-close')})
      } else if(section==='deposits') {
        setData({deposits:await readBackendRecords(root+'/deposits')})
      } else if(section==='item_returns') {
        setData({item_returns:await readBackendRecords(root+'/item-returns')})
      } else if(section==='cash_reversals') {
        setData({cash_reversals:await readBackendRecords(root+'/cash-reversals')})
      } else if (section === 'pos_authorizations') {
        setData({pos_authorizations:await readBackendRecords(root+'/pos-authorizations')})
      } else if (section === 'electronic_evidence') {
        setData({electronic_evidence: await readBackendRecords(root+'/electronic-evidence?start='+encodeURIComponent(start)+'&end='+encodeURIComponent(end))})
      } else if (section === 'customer_credit_receipts') {
        setData(await readBackendPayload(root+'/customer-credit-receipts'))
      } else if (section === 'supplier_balances') {
        setData(await readBackendPayload(root+'/supplier-balances'))
      } else if (section === 'customer_receivables') {
        setData(await readBackendPayload(root+'/customer-receivables?as_of='+encodeURIComponent(end)))
      } else if (section === 'reconciliations') {
        setData({reconciliations: await readBackendRecords(root + '/reconciliations?start=' + encodeURIComponent(start) + '&end=' + encodeURIComponent(end))})
      } else if (section === 'asset_disposals') {
        setData(await readBackendPayload(root+'/asset-disposals'))
      } else if (section === 'asset_receipt_evidence') {
        setData({asset_receipt_evidence:await readBackendRecords(root+'/asset-receipts?start='+encodeURIComponent(start)+'&end='+encodeURIComponent(end))})
      } else if (assetSections.includes(section)) {
        setData(await readBackendPayload(root + '/assets?start=' + encodeURIComponent(start) + '&end=' + encodeURIComponent(end)))
      } else {
        setData(await readBackendPayload(root + '/statements?start=' + encodeURIComponent(start) + '&end=' + encodeURIComponent(end)))
      }
      setLoadedAt(Date.now())
    } catch (e) { setError(errorMessage(e));setLoadedAt(null) } finally { setBusy(false) }
  }
  async function mutate(action: () => Promise<unknown>) {
    setBusy(true); setError('')
    try { await action(); await refresh() } catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }
  const rows = data[section] || []
  const tableWindow=registerPage(rows,tablePage,50)
  const activeGroup=reportGroups.find(([,keys])=>(keys as readonly string[]).includes(section))?.[0]
  const industryReportAllowed=(key:string)=>(app.user.industryModules==null&&app.user.deploymentProfile!=='combined')||!hotelFinanceSections.has(key)||hasIndustryModule(app.user,'hospitality')
  const availableReports=(keys:readonly string[])=>sections.filter(([key])=>industryReportAllowed(key)&&keys.includes(key)&&(!['customer_receivables','customer_credit_receipts','supplier_balances','bank_statements','asset_disposals','payroll_accruals','department_performance','period_close','event_finance'].includes(key)||['financial manager','general manager'].includes(role)))
  const periods=['mtd_actual','mtd_budget','mtd_ly_actual','ytd_actual','ytd_budget','ytd_ly_actual']
  const pair=(key:string)=>[key,key+'_pct']
  const columns = ['hotel_profitability','hotel_department_profitability'].includes(section)?[...periods.slice(0,3).flatMap(pair),'label',...periods.slice(3).flatMap(pair)]:rows.length ? Object.keys(rows[0]).filter(k => k !== 'id') : []
  const cell = (v: unknown) => typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v ?? '')
  async function exportExcel(){
    if (!selectedPeriod) { setError('Select a valid reporting date no later than today.'); return }
    setBusy(true);setError('')
    try{await downloadHotelProfitability(selectedPeriod.start,selectedPeriod.end)}catch(e){setError(errorMessage(e))}finally{setBusy(false)}
  }
  function selectReport(next: string) {
    setSection(next);setData({});setError('');setLoadedAt(null);setTablePage(1)
    if (isProfitabilityReport(next)) {
      const period = profitabilityPeriod(reportingToday())!
      setStart(period.start);setEnd(period.end)
      void refresh(next,period.start,period.end)
    }
  }
  function changeEnd(value: string) {
    setEnd(value);setData({});setError('');setLoadedAt(null);setTablePage(1)
    if (profitability) setStart(profitabilityPeriod(value)?.start || '')
  }
  function exportCsv() {
    const quote = (value: unknown) => '"' + cell(value).replace(/^[=+@-](?=[^0-9])/, "'$&").replace(/"/g, '""') + '"'
    const csv = [columns.map(quote).join(','), ...rows.map(r => columns.map(c => quote(r[c])).join(','))].join('\n')
    const url = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}))
    const link = document.createElement('a'); link.href = url; link.download = section + '-provisional.csv'; link.click(); URL.revokeObjectURL(url)
  }
  return <section className="fr-workspace">
    <OperationalHeader className="fr-heading" area="Finance / Reporting" title="Financial Reports" icon="bar_chart" description={`Property: ${app.user.branchName||'Assigned property'} · UGX · Reported from posted, property-scoped evidence.`}/>
    <p className="fr-reconciliation-note" role="status">Statements draw automatically from posted internal journals. POS reports are operational evidence only; reconciliation remains required before revenue, cash, receivables, assets or opening balances are finalized.</p>
    <nav className="axis-finance-groups" aria-label="Financial report categories">{reportGroups.map(([group,keys])=>{const reports=availableReports(keys);return reports.length>0&&<button type="button" key={group} disabled={busy} aria-pressed={activeGroup===group} onClick={()=>{if(activeGroup!==group)selectReport(reports[0][0])}}>{groupLabel(group)}</button>})}</nav>
    <div className="fr-controls">
      <label>Report <select value={section} disabled={busy} onChange={e=>selectReport(e.target.value)}>{reportGroups.map(([group,keys])=><optgroup key={group} label={groupLabel(group)}>{sections.filter(([key])=>industryReportAllowed(key)&&(keys as readonly string[]).includes(key)&&(!['customer_receivables','customer_credit_receipts','supplier_balances','bank_statements','asset_disposals','payroll_accruals','department_performance','period_close','event_finance'].includes(key)||['financial manager','general manager'].includes(role))).map(([k,v])=><option key={k} value={k}>{reportLabel(k,v)}</option>)}</optgroup>)}</select></label>
      {!['pos_sales','bank_statements','payroll_accruals','period_close','event_finance'].includes(section)&&<>{!['customer_receivables','customer_credit_receipts','supplier_balances','asset_disposals'].includes(section)&&<label>{profitability?'MTD from (automatic)':'From'} <input type="date" value={profitability?(selectedPeriod?.start || ''):start} readOnly={profitability} disabled={busy} onChange={e=>{setStart(e.target.value);setData({});setError('');setLoadedAt(null);setTablePage(1)}} /></label>}
      {!['customer_credit_receipts','supplier_balances','asset_disposals'].includes(section)&&<label>{section==='customer_receivables'?'As of':profitability?'Reporting date':'To'} <input type="date" value={end} disabled={busy} max={profitability?reportingToday():undefined} min={profitability?'1901-01-01':undefined} onChange={e=>changeEnd(e.target.value)} /></label>}
      <button type="button" className="fr-load-primary" disabled={busy||(profitability&&!selectedPeriod)} onClick={()=>void refresh()}>{busy?'Loading…':'Load report'}</button>
      <button type="button" disabled={!rows.length||busy} onClick={exportCsv}>Export CSV</button>
      {['hotel_profitability','hotel_department_profitability'].includes(section)&&<button type="button" disabled={busy||!selectedPeriod} onClick={()=>void exportExcel()}>Export Excel (.xlsx)</button>}
      <button type="button" disabled={!rows.length||busy} onClick={()=>window.print()}>Print</button></> }
    </div>
    {section==='pos_sales'&&<DetailedPOSSalesReport/>}
    {section==='bank_statements'&&<BankStatementCentre/>}
    {section==='payroll_accruals'&&<PayrollAccrualCentre/>}
    {section==='period_close'&&<PeriodCloseCentre/>}
    {section==='event_finance'&&<EventFinanceCentre/>}
    {error && <p className="fr-error" role="alert">{error}</p>}
    {!['pos_sales','bank_statements','payroll_accruals','period_close','event_finance'].includes(section)&&<div className="axis-report-status" role="status"><Icon name={busy?'refresh':error?'error':loadedAt?'check_circle':'info'} size={16}/>{busy?'Retrieving report…':error?'Report unavailable':loadedAt?'Report retrieved at '+new Date(loadedAt).toLocaleTimeString()+' · '+rows.length.toLocaleString()+' primary rows':'Select a reporting period and load the report.'}</div>}
    {section==='trial_balance'&&<div className="fr-action-form"><h2>Daily revenue, tax and payment summary</h2><p>Choose the same From and To date for a single day. Select the approved tax liability accounts and reload. Tax selection is not a permanent account mapping.</p>
      <label>Tax liability accounts<select multiple value={taxCodes} disabled={busy} onChange={e=>setTaxCodes(Array.from(e.target.selectedOptions,x=>x.value))}>{(data.tax_accounts||[]).map(r=><option key={String(r.code)} value={String(r.code)}>{String(r.code)} · {String(r.name)}</option>)}</select></label>
      {(data.daily_summary||[]).map(r=><p key={String(r.label)}>{String(r.label)}: <strong>{r.amount==null?'Not selected':display(r.amount)}</strong></p>)}
      <h3>Trial balance totals (UGX)</h3>{(data.totals||[]).map((r,i)=><p key={i}>{Object.entries(r).map(([k,v])=>k.replaceAll('_',' ')+': '+display(v)).join(' · ')}</p>)}
      <h3>Registered POS collections before refunds (separate evidence)</h3>{(data.pos_collections||[]).map((r,i)=><p key={i}>{String(r.channel)} · {String(r.posting)} · UGX {display(r.amount)}</p>)}
      <h3>Registered refunds (not additional sales)</h3>{(data.refund_evidence||[]).map((r,i)=><p key={i}>{String(r.source)} · {String(r.posting)} · UGX {display(r.amount)}</p>)}
      <h3>Other registered payment evidence</h3><p>Deposit applications are noncash; do not add them to collections. Bank receipts and refunds may already be included in posted GL cash movement.</p>{(data.other_payment_evidence||[]).map((r,i)=><p key={i}>{String(r.source)} · {String(r.posting)} · UGX {display(r.amount)}</p>)}
      <h3>Registered reservation deposits (not revenue)</h3>{(data.deposit_receipts||[]).map((r,i)=><p key={i}>{String(r.posting)} · UGX {display(r.amount)}</p>)}</div>}
    {section==='department_journal'&&<div className="fr-action-form"><h2>Department code register and review</h2><p>Use actual client-approved codes only. Posted lines remain unallocated until reviewed. Attribution never changes a journal amount or creates a posting.</p>
      {role==='financial manager'&&<form onSubmit={e=>{e.preventDefault();void mutate(async()=>{await createBackendRecord(root+'/department-codes',deptForm);setDeptForm({code:'',name:'',evidence:''})})}}><label>Department code<input required maxLength={30} value={deptForm.code} onChange={e=>setDeptForm({...deptForm,code:e.target.value})}/></label><label>Department name<input required maxLength={100} value={deptForm.name} onChange={e=>setDeptForm({...deptForm,name:e.target.value})}/></label><label>Approved code evidence<input required minLength={12} maxLength={500} value={deptForm.evidence} onChange={e=>setDeptForm({...deptForm,evidence:e.target.value})}/></label><button disabled={busy}>Register code</button></form>}
      {role==='general manager'&&<form onSubmit={async e=>{e.preventDefault();if((await confirmAction('Record reviewed department attribution for selected posted lines?')))void mutate(async()=>{await createBackendRecord(root+'/department-attribution',{department:deptId,lines:deptLines,evidence:deptEvidence});setDeptEvidence('');setDeptLines([])})}}><label>Department<select required value={deptId} onChange={e=>setDeptId(e.target.value)}><option value="">Choose reviewed code</option>{(data.departments||[]).map(r=><option key={String(r.id)} value={String(r.id)}>{String(r.code)} · {String(r.name)}</option>)}</select></label><label>Unallocated journal lines (select up to 200)<select multiple value={deptLines} onChange={e=>setDeptLines(Array.from(e.target.selectedOptions,x=>x.value))}>{rows.filter(r=>r.attribution==='unallocated').map(r=><option key={String(r.id)} value={String(r.id)}>{String(r.journal)} · {String(r.account)} · {display(r.debit)} / {display(r.credit)}</option>)}</select></label><label>Reviewed source evidence<input required minLength={12} maxLength={500} value={deptEvidence} onChange={e=>setDeptEvidence(e.target.value)}/></label><button disabled={busy||!deptId||!deptLines.length||deptLines.length>200}>Confirm attribution</button></form>}
      <h3>Automatic attribution policies</h3><p>Approved accommodation, POS outlet and payroll department mappings apply to eligible new postings. Payroll splits are calculated from finalized payroll; incomplete mappings leave the entire accrual unallocated.</p>
      {role==='financial manager'&&<form onSubmit={e=>{e.preventDefault();void mutate(async()=>{await createBackendRecord(root+'/department-mappings',{...deptMapping,outlet:deptMapping.outlet||null,payroll_department:deptMapping.payroll_department||null});setDeptMapping(old=>({...old,evidence:''}))})}}><label>Source<select value={deptMapping.payroll_department?'payroll:'+deptMapping.payroll_department:deptMapping.outlet?'outlet:'+deptMapping.outlet:''} onChange={e=>setDeptMapping({...deptMapping,outlet:e.target.value.startsWith('outlet:')?e.target.value.slice(7):'',payroll_department:e.target.value.startsWith('payroll:')?e.target.value.slice(8):''})}><option value="">Accommodation nightly charges</option>{(data.mapping_outlets||[]).map(r=><option key={String(r.id)} value={'outlet:'+String(r.id)}>POS · {String(r.name)}</option>)}{(data.mapping_payroll_departments||[]).map(r=><option key={String(r.id)} value={'payroll:'+String(r.id)}>Payroll · {String(r.name)}</option>)}</select></label><label>Department<select required value={deptMapping.department} onChange={e=>setDeptMapping({...deptMapping,department:e.target.value})}><option value="">Choose code</option>{(data.departments||[]).map(r=><option key={String(r.id)} value={String(r.id)}>{String(r.code)} · {String(r.name)}</option>)}</select></label><label>Effective date<input type="date" min={reportingToday()} required value={deptMapping.effective_date} onChange={e=>setDeptMapping({...deptMapping,effective_date:e.target.value})}/></label><label>Policy evidence<input required minLength={12} maxLength={500} value={deptMapping.evidence} onChange={e=>setDeptMapping({...deptMapping,evidence:e.target.value})}/></label><button disabled={busy}>Submit mapping for review</button></form>}
      {(data.department_mappings||[]).map(r=><article className="fr-document" key={String(r.id)}><strong>{String(r.scope)==='accommodation'?'Accommodation':String((data.mapping_outlets||[]).find(o=>'outlet:'+String(o.id)===r.scope)?.name??(data.mapping_payroll_departments||[]).find(o=>'payroll:'+String(o.id)===r.scope)?.name??r.scope)} · {String(r.department)} · {String(r.status)}</strong><p>Effective {String(r.effective_date)} · {String(r.evidence)}</p>{role==='general manager'&&r.status==='draft'&&(['approved','rejected'] as const).map(decision=><button key={decision} disabled={busy} onClick={async ()=>{const note=(await promptAction('Record independent policy review (12+ characters)'));if(note&&note.trim().length>=12)void mutate(()=>runBackendAction(root+'/department-mappings',String(r.id),'decision',{decision,note:note.trim()}))}}>{decision==='approved'?'Approve mapping':'Reject mapping'}</button>)}</article>)}
      <h3>Shared expense allocation</h3><p>Choose an unallocated posted expense debit. Provide approved percentages or recorded consumption units. The balancing account is unchanged; this is cost reporting, not a new journal.</p>
      {role==='financial manager'&&<form onSubmit={e=>{e.preventDefault();void mutate(async()=>{await createBackendRecord(root+'/shared-costs',{...shared,shares});setShared({line:'',basis:'percentage',unit:'',evidence:''});setShares([{department:'',weight:''},{department:'',weight:''}])})}}>
        <label>Expense line<select required value={shared.line} onChange={e=>setShared({...shared,line:e.target.value})}><option value="">Choose posted expense</option>{rows.filter(r=>r.attribution==='unallocated'&&r.kind==='expense'&&Number(r.debit)>0&&!String(r.journal).startsWith('payroll-accrual:')).map(r=><option key={String(r.id)} value={String(r.id)}>{String(r.journal)} · {String(r.account_name)} · UGX {display(r.debit)}</option>)}</select></label>
        <label>Allocation basis<select value={shared.basis} onChange={e=>setShared({...shared,basis:e.target.value,unit:''})}><option value="percentage">Percentage</option><option value="consumption">Recorded consumption</option></select></label>
        {shared.basis==='consumption'&&<label>Unit<input required maxLength={40} placeholder="kWh, litres, hours..." value={shared.unit} onChange={e=>setShared({...shared,unit:e.target.value})}/></label>}
        {shares.map((s,i)=><div key={i}><label>Department {i+1}<select required value={s.department} onChange={e=>setShares(old=>old.map((v,j)=>j===i?{...v,department:e.target.value}:v))}><option value="">Choose code</option>{(data.departments||[]).map(d=><option key={String(d.id)} value={String(d.id)}>{String(d.code)} · {String(d.name)}</option>)}</select></label><label>{shared.basis==='percentage'?'Percent':'Recorded units'}<input required type="number" min=".0001" step=".0001" value={s.weight} onChange={e=>setShares(old=>old.map((v,j)=>j===i?{...v,weight:e.target.value}:v))}/></label>{shares.length>2&&<RowAction icon="delete" tone="danger" label={`Remove department ${i+1}`} disabled={busy} onClick={()=>setShares(old=>old.filter((_,j)=>j!==i))}/>}</div>)}
        <button type="button" disabled={busy||shares.length>=50} onClick={()=>setShares(old=>[...old,{department:'',weight:''}])}>Add department</button>
        <label>Evidence<input required minLength={12} maxLength={500} value={shared.evidence} onChange={e=>setShared({...shared,evidence:e.target.value})}/></label><button disabled={busy}>Submit shared cost for review</button></form>}
      {(data.shared_cost_proposals||[]).map(p=><article className="fr-document" key={String(p.id)}><strong>{String(p.journal)} · {String(p.account)} · UGX {display(p.amount)} · {String(p.status)}</strong><p>{String(p.basis)} {String(p.unit||'')} · {String(p.evidence)}</p>{(Array.isArray(p.shares)?p.shares as Row[]:[]).map(s=><p key={String(s.department)}>{String(s.code)} · {String(s.weight)} · UGX {display(s.amount)}</p>)}{role==='general manager'&&p.status==='draft'&&(['approved','rejected'] as const).map(decision=><button key={decision} disabled={busy} onClick={async ()=>{const note=(await promptAction('Independent allocation review evidence (12+ characters)'));if(note&&note.trim().length>=12)void mutate(()=>runBackendAction(root+'/shared-costs',String(p.id),'decision',{decision,note:note.trim()}))}}>{decision==='approved'?'Approve allocation':'Reject allocation'}</button>)}</article>)}
      <h3>Department-to-GL reconciliation (UGX)</h3>{(data.department_reconciliation||[]).map((r,i)=><div key={i}><p>Debit difference: <strong>{display(r.debit_difference)}</strong> · Credit difference: <strong>{display(r.credit_difference)}</strong></p><p>Unallocated debit: {display(r.unallocated_debit)} · Unallocated credit: {display(r.unallocated_credit)}. Zero reconciliation difference does not imply complete allocation.</p></div>)}
      <h3>Department totals (UGX)</h3><div className="fr-wide-table"><table><thead><tr>{['Code','Department','Debits','Credits','Net revenue','Net expense','Liability credits','Liability debits'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{(data.department_totals||[]).map((r,i)=><tr key={i}>{['department_code','department','debit','credit','revenue','expense','liability_credit','liability_debit'].map((k,j)=><td key={k}>{j<2?String(r[k]):display(r[k])}</td>)}</tr>)}</tbody></table></div></div>}
    <StatementPreview section={section} rows={rows} start={start} end={end}/>
    {section==='department_performance'&&<section className="fr-document"><h2>{retailWorkspace?'Retail financial performance & payroll coverage':'Department performance & payroll coverage'}</h2><p>{retailWorkspace?'Posted supermarket branch revenue, expenses and contribution. Linked payroll is included in expenses. Department allocations and budget comparisons are not inferred.':'Posted GL contribution by approved client summary mapping. Linked payroll is a subset of expense, never added again. Other expenses include cost of sales, unlinked payroll and overhead. Budget comparisons require approved complete months. No assumed internal charge-outs.'}</p>{!!data.performance_totals?.length&&<div className="fr-wide-table"><table><thead><tr><th>Revenue UGX</th><th>Expenses UGX</th><th>Linked payroll UGX</th><th>Net contribution UGX</th><th>Budget contribution UGX</th><th>Favourable variance UGX</th></tr></thead><tbody>{data.performance_totals.map((r,i)=><tr key={i}>{['revenue','expenses','linked_payroll','contribution','budget_contribution','variance'].map(k=><td key={k}>{r[k]===null?'—':cell(r[k])}</td>)}</tr>)}</tbody></table></div>}{!!data.payroll_coverage?.length&&<div className="fr-wide-table"><h3>Finalized payroll coverage</h3><table><thead><tr><th>Period</th><th>HR gross + employer NSSF</th><th>Linked posted expense</th><th>Status</th></tr></thead><tbody>{data.payroll_coverage.map(r=><tr key={String(r.period)}>{['period','hr_cost','posted_cost','status'].map(k=><td key={k}>{cell(r[k])}</td>)}</tr>)}</tbody></table></div>}{!!data.payroll_department_trace?.length&&<div className="fr-wide-table"><h3>Payroll department-to-ledger trace (subset)</h3><table><thead><tr>{['Period','HR department','Expense type','Account','Mapped group','Amount UGX'].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{data.payroll_department_trace.map((r,i)=><tr key={i}>{['period','department','expense_type','account','mapped_group','amount'].map(k=><td key={k}>{cell(r[k])}</td>)}</tr>)}</tbody></table></div>}</section>}
    {section==='asset_disposals'&&<section className="fr-action-form"><h2>Asset disposal and derecognition</h2><p>Use an actual completed month-end disposal date after all required depreciation is posted. For a sale, first post the separately verified investing bank receipt to a dedicated noncash disposal-clearing liability. Only approved non-taxable disposals are supported. The disposal journal clears that receipt; it does not debit the bank twice.</p>{role==='financial manager'&&<form onSubmit={e=>{e.preventDefault();void mutate(async()=>{await createBackendRecord(root+'/asset-disposals',{...disposal,receipt_journal:disposal.receipt_journal||null,clearing_account:disposal.clearing_account||'',result_account:disposal.result_account||''});setDisposal({asset:'',method:'write_off',disposal_date:'',receipt_journal:'',clearing_account:'',result_account:'',evidence:'',confirmed:false})})}}><label>Asset<select required value={disposal.asset} onChange={e=>setDisposal(p=>({...p,asset:e.target.value}))}><option value="">Select active asset</option>{(data.disposal_assets||[]).map(r=><option key={String(r.id)} value={String(r.id)}>{cell(r.tag)} · {cell(r.name)}</option>)}</select></label><label>Method<select value={disposal.method} onChange={e=>setDisposal(p=>({...p,method:e.target.value,receipt_journal:'',clearing_account:'',result_account:''}))}><option value="write_off">Write off</option><option value="sale">Sale with verified proceeds</option></select></label><label>Actual disposal month end<input required type="date" value={disposal.disposal_date} onChange={e=>setDisposal(p=>({...p,disposal_date:e.target.value}))}/></label>{disposal.method==='sale'&&<><label>Posted investing receipt journal<select required value={disposal.receipt_journal} onChange={e=>setDisposal(p=>({...p,receipt_journal:e.target.value}))}><option value="">Select receipt</option>{(data.disposal_receipts||[]).map(r=><option key={String(r.id)} value={String(r.id)}>{cell(r.source_key)} · {cell(r.business_date)}</option>)}</select></label><label>Disposal-clearing liability account<select required value={disposal.clearing_account} onChange={e=>setDisposal(p=>({...p,clearing_account:e.target.value}))}><option value="">Select account</option>{(data.disposal_accounts||[]).filter(r=>r.kind==='liability').map(r=><option key={String(r.code)} value={String(r.code)}>{cell(r.code)} · {cell(r.name)}</option>)}</select></label></>}<label>Gain or loss account (leave blank if nil)<select value={disposal.result_account} onChange={e=>setDisposal(p=>({...p,result_account:e.target.value}))}><option value="">None</option>{(data.disposal_accounts||[]).filter(r=>['revenue','expense'].includes(String(r.kind))).map(r=><option key={String(r.code)} value={String(r.code)}>{cell(r.code)} · {cell(r.name)}</option>)}</select></label><label>Disposal authority, physical evidence and approved tax treatment<textarea required minLength={12} maxLength={500} value={disposal.evidence} onChange={e=>setDisposal(p=>({...p,evidence:e.target.value}))}/></label><label><input required type="checkbox" checked={disposal.confirmed} onChange={e=>setDisposal(p=>({...p,confirmed:e.target.checked}))}/> Confirm actual disposal, reconciled source and no tax due or prior derecognition</label><button disabled={busy||!disposal.confirmed}>Prepare disposal journal</button></form>}{rows.filter(r=>(role==='general manager'&&r.status==='draft')||(role==='financial manager'&&r.status==='approved')).map(r=><article key={String(r.id)}><p>{cell(r.tag)} · NBV {cell(r.net_book_value)} · proceeds {cell(r.proceeds)} · gain/loss {cell(r.gain_loss)}</p><button disabled={busy} onClick={()=>void mutate(()=>runBackendAction(root+'/journals',String(r.journal),role==='general manager'?'approve':'post'))}>{role==='general manager'?'Independently approve':'Post approved disposal'}</button></article>)}</section>}
    {section==='customer_credit_receipts'&&<section className="fr-action-form"><h2>Allocate verified bank receipt</h2><p>One external bank reference per charge allocation. Drafts reserve outstanding amounts; only posted receipts reduce receivables. Confirm the deposit on the actual statement and no prior GL posting. This is not a payment gateway.</p>{role==='financial manager'&&<form onSubmit={e=>{e.preventDefault();void mutate(async()=>{await createBackendRecord(root+'/customer-credit-receipts',creditReceipt);setCreditReceipt({charge:'',amount:'',reference:'',bank_account:'',evidence:'',verified:false})})}}><label>Outstanding charge<select required value={creditReceipt.charge} onChange={e=>setCreditReceipt(old=>({...old,charge:e.target.value}))}><option value="">Select charge</option>{(data.credit_targets||[]).map(r=><option key={String(r.id)} value={String(r.id)}>{cell(r.reference)} · {cell(r.customer)} · available UGX {cell(r.available)}</option>)}</select></label><label>Bank cash-equivalent ledger<select required value={creditReceipt.bank_account} onChange={e=>setCreditReceipt(old=>({...old,bank_account:e.target.value}))}><option value="">Select account</option>{(data.credit_banks||[]).map(r=><option key={String(r.code)} value={String(r.code)}>{cell(r.code)} · {cell(r.name)}</option>)}</select></label><label>Verified bank reference<input required maxLength={100} value={creditReceipt.reference} onChange={e=>setCreditReceipt(old=>({...old,reference:e.target.value}))}/></label><label>Amount UGX<input required type="number" min="0.01" step="0.01" value={creditReceipt.amount} onChange={e=>setCreditReceipt(old=>({...old,amount:e.target.value}))}/></label><label>Bank statement evidence<textarea required minLength={12} maxLength={500} value={creditReceipt.evidence} onChange={e=>setCreditReceipt(old=>({...old,evidence:e.target.value}))}/></label><label><input type="checkbox" required checked={creditReceipt.verified} onChange={e=>setCreditReceipt(old=>({...old,verified:e.target.checked}))}/> Verified funds and checked for prior posting</label><button disabled={busy||!creditReceipt.verified}>Prepare allocation</button></form>}{rows.filter(r=>(role==='general manager'&&r.status==='draft')||(role==='financial manager'&&r.status==='approved')).map(r=><article key={String(r.id)}><p>{cell(r.reference)} · {cell(r.customer)} · UGX {cell(r.amount)} · {cell(r.status)}</p><button disabled={busy} onClick={()=>void mutate(()=>runBackendAction(root+'/journals',String(r.journal),role==='general manager'?'approve':'post'))}>{role==='general manager'?'Independently approve':'Post approved receipt'}</button></article>)}</section>}
    {section==='supplier_balances'&&<section className="fr-document"><h2>Supplier balances · current operational snapshot</h2><p>Approved invoices less posted supplier payments and credit notes. Released instructions are not settled payments. This is not a historical statement or native GL reconciliation.</p>{!!data.supplier_summary?.length&&<div className="fr-wide-table"><table><thead><tr><th>Supplier</th><th>Invoices UGX</th><th>Settled UGX</th><th>Credits UGX</th><th>Outstanding UGX</th><th>Pending instructions UGX</th></tr></thead><tbody>{data.supplier_summary.map(r=><tr key={String(r.supplier_id)}>{['supplier','invoiced','paid','credited','outstanding','pending'].map(k=><td key={k}>{cell(r[k])}</td>)}</tr>)}</tbody></table></div>}</section>}
    {section==='customer_receivables'&&<section className="fr-document"><h2>Customer receivables · {end}</h2><p>Posted source documents only. Membership uses contractual due dates; other charges use age since posting, not overdue days. Pending receipts do not reduce the posted balance. Unallocated GL movements and opening balances appear as differences, not inferred customer payments.</p>{!!data.ar_summary?.length&&<div className="fr-wide-table"><table><thead><tr><th>Account</th><th>Tracked balance UGX</th><th>GL debit balance UGX</th><th>Unexplained difference UGX</th></tr></thead><tbody>{data.ar_summary.map(r=><tr key={String(r.account)}><td>{cell(r.account)}</td><td>{cell(r.tracked_balance)}</td><td>{cell(r.gl_balance)}</td><td>{cell(r.difference)}</td></tr>)}</tbody></table></div>}{!!data.ar_customers?.length&&<div className="fr-wide-table"><h3>Customer balances</h3><table><thead><tr><th>Customer</th><th>Posted charges</th><th>Posted allocations</th><th>Tracked balance</th></tr></thead><tbody>{data.ar_customers.map(r=><tr key={String(r.customer_id)}><td>{cell(r.customer)}</td><td>{cell(r.charged)}</td><td>{cell(r.allocated)}</td><td>{cell(r.balance)}</td></tr>)}</tbody></table></div>}{!!data.ar_exceptions?.length&&<div role="alert"><h3>Excluded source exceptions</h3>{data.ar_exceptions.map((r,i)=><p key={i}>{cell(r.reference)}: {cell(r.reason)}</p>)}</div>}</section>}
    {['hotel_profitability','hotel_department_profitability'].includes(section)&&<><p className="fr-reconciliation-note">{selectedPeriod ? `MTD: ${selectedPeriod.start} to ${selectedPeriod.end} · YTD: ${selectedPeriod.ytdStart} to ${selectedPeriod.end}. ` : 'Select a valid current or historical reporting date. '} Full-month approved budgets only. Room actuals require complete approved daily evidence; ARR and RevPAR require posted lodging reconciliation. Department percentages use mapped revenue where available. Direct subsets must not be added to consolidated figures; Laundry and Staff Cafeteria allocations remain unavailable.</p><HotelProfitabilityPreview rows={rows} end={end} department={section==='hotel_department_profitability'}/></>}
    {section==='room_statistics'&&<section className="fr-action-form"><h2>Daily room-night evidence</h2><p>Enter verified completed business dates from the front-office night report and approved FX evidence. Available rooms exclude approved out-of-order inventory. Paid nights are a subset of occupied nights. Revenue is net lodging-only UGX, excluding taxes and unrelated charges.</p>{role==='financial manager'&&<form onSubmit={e=>{e.preventDefault();void mutate(async()=>{await createBackendRecord(root+'/room-statistics',roomStats);setRoomStats({business_date:'',available:'',occupied:'',paid:'',room_revenue:'',exchange_rate:'',evidence:''})})}}><label>Business date<input required type="date" value={roomStats.business_date} onChange={e=>setRoomStats(old=>({...old,business_date:e.target.value}))}/></label>{(['available','occupied','paid','room_revenue','exchange_rate'] as const).map(k=><label key={k}>{({available:'Available room nights',occupied:'Occupied room nights',paid:'Paid room nights',room_revenue:'Net lodging revenue UGX',exchange_rate:'UGX per USD'})[k]}<input required type="number" min={k==='exchange_rate'?'0.000001':'0'} step={k==='exchange_rate'?'0.000001':k==='room_revenue'?'0.01':'1'} value={roomStats[k]} onChange={e=>setRoomStats(old=>({...old,[k]:e.target.value}))}/></label>)}<label>Night report and FX source evidence<textarea required minLength={12} maxLength={500} value={roomStats.evidence} onChange={e=>setRoomStats(old=>({...old,evidence:e.target.value}))}/></label><button disabled={busy}>Submit daily statistics</button></form>}{role==='general manager'&&rows.filter(row=>row.status==='pending').map(row=><article key={String(row.id)}><h3>{String(row.business_date)}</h3><p>Available {String(row.available)} · Occupied {String(row.occupied)} · Paid {String(row.paid)} · Revenue UGX {String(row.room_revenue)} · FX {String(row.exchange_rate)}</p><p>{String(row.evidence)}</p>{(['approved','rejected'] as const).map(decision=><button key={decision} disabled={busy} onClick={async ()=>{const note=(await promptAction('Independent review evidence (12+ characters)'));if(note&&note.trim().length>=12)void mutate(()=>runBackendAction(root+'/room-statistics',String(row.id),'review',{decision,note:note.trim()}))}}>{decision==='approved'?'Approve':'Reject'}</button>)}</article>)}</section>}
    {section==='hotel_budgets'&&<section className="fr-action-form"><h2>Monthly budget · {start.slice(0,7)}</h2><p>Budget amounts use each account's natural balance: revenue credit-positive, expense debit-positive. Enter explicit zero where approved. Budgets do not create accounting journals.</p>{role==='financial manager'&&!!data.budget_accounts?.length&&!rows.some(r=>r.status==='approved'||r.status==='pending')&&<form onSubmit={e=>{e.preventDefault();void mutate(()=>createBackendRecord(root+'/hotel-budgets',{month:start.slice(0,7)+'-01',amounts:budgetValues,evidence:budgetEvidence}))}}><div className="fr-wide-table"><table className="fr-budget-entry"><thead><tr><th>Account</th><th>Type</th><th>Summary row</th><th>Detail row</th><th>Budget UGX</th></tr></thead><tbody>{data.budget_accounts.map(a=><tr key={String(a.code)}><td>{String(a.code)} — {String(a.name)}</td><td>{String(a.kind)}</td><td>{String(a.summary_row)}</td><td>{String(a.detail_row??'—')}</td><td><input aria-label={'Budget '+String(a.code)} required inputMode="decimal" type="number" step="0.01" value={budgetValues[String(a.code)]??''} onChange={e=>setBudgetValues(old=>({...old,[String(a.code)]:e.target.value}))}/></td></tr>)}</tbody></table></div><label>Approved budget source / evidence<textarea minLength={12} maxLength={500} required value={budgetEvidence} onChange={e=>setBudgetEvidence(e.target.value)}/></label><button disabled={busy||budgetEvidence.trim().length<12||data.budget_accounts.some(a=>!(String(a.code) in budgetValues)||budgetValues[String(a.code)].trim()==='')}>Submit monthly budget for approval</button></form>}{rows.map(row=><article key={String(row.id)} className="fr-document"><h3>{String(row.month)} · {String(row.status)}</h3><p>Prepared by {String(row.prepared_by)} · {String(row.account_count)} accounts</p><p>{String(row.evidence)}</p><div className="fr-wide-table"><table><thead><tr><th>Account</th><th>Budget UGX</th></tr></thead><tbody>{Object.entries((row.amounts||{}) as Record<string,string>).map(([code,amount])=><tr key={code}><td>{code}</td><td>{display(amount)}</td></tr>)}</tbody></table></div>{row.review_note&&<p>Review: {String(row.review_note)}</p>}{role==='general manager'&&row.status==='pending'&&(['approved','rejected'] as const).map(decision=><button type="button" disabled={busy} key={decision} onClick={async ()=>{const note=(await promptAction('Record independent review evidence (12+ characters)'));if(note&&note.trim().length>=12)void mutate(()=>runBackendAction(root+'/hotel-budgets',String(row.id),'review',{decision,note:note.trim()}))}}>{decision==='approved'?'Approve budget':'Reject budget'}</button>)}</article>)}</section>}
    {(section==='asset_register'||section==='asset_receipt_evidence')&&<p className="fr-reconciliation-note">Received equipment is not automatically a capitalised asset. {section==='asset_register'?<button type="button" disabled={busy} onClick={()=>{setSection('asset_receipt_evidence');void refresh('asset_receipt_evidence')}}>View received asset evidence</button>:'Review received units and linked asset tags. Finance can prepare a draft acquisition after confirming the cost has not already been capitalised. General Manager approval and Finance posting are required.'}</p>}
    {section==='asset_receipt_evidence'&&role==='financial manager'&&<form className="fr-action-form" onSubmit={e=>{e.preventDefault();void mutate(async()=>{await createBackendRecord(root+'/asset-acquisitions',acquisition);setAcquisition(old=>({...old,tag:'',serial_number:'',evidence:'',confirm_unposted:false}))})}}>
      <h2>Prepare a receipt-backed asset acquisition</h2><p>Register one tagged physical unit at a time. Cost is calculated from the accepted receipt. Confirm the appropriate clearing, inventory, expense or liability offset against the supplier invoice and GL; do not duplicate a prior capitalisation. This prepares a draft journal only; no stock movement is posted. Depreciation starts the following calendar month.</p>
      <label>Accepted receipt unit<select required value={acquisition.receipt_id} onChange={e=>{const row=rows.find(r=>String(r.id)===e.target.value);setAcquisition(old=>({...old,receipt_id:e.target.value,location:String(row?.destination||''),confirm_unposted:false}))}}><option value="">Select asset receipt</option>{rows.filter(r=>r.can_prepare===true).map(r=><option key={String(r.id)} value={String(r.id)}>{String(r.grn)} · {String(r.article)} · {String(r.remaining_units)} available</option>)}</select></label>
      <label>Category<select value={acquisition.category} onChange={e=>setAcquisition(old=>({...old,category:e.target.value,annual_rate:''}))}>{assetCategories.map(([key,name])=><option key={key} value={key}>{name}</option>)}</select></label>
      {(['tag','location','serial_number','in_service_date','residual_value','annual_rate','cost_account','accumulated_account','expense_account','offset_account'] as const).map(key=><label key={key}>{key.replace(/_/g,' ')}<input required={key!=='serial_number'} type={key==='in_service_date'?'date':key==='residual_value'||key==='annual_rate'?'number':'text'} step={key==='annual_rate'||key==='residual_value'?'0.01':undefined} min={key==='annual_rate'||key==='residual_value'?'0':undefined} max={key==='annual_rate'?'100':key==='in_service_date'?today():undefined} value={acquisition[key]} onChange={e=>setAcquisition(old=>({...old,[key]:e.target.value}))}/></label>)}
      <label>Invoice, GL and physical verification evidence<textarea required minLength={12} maxLength={4000} value={acquisition.evidence} onChange={e=>setAcquisition(old=>({...old,evidence:e.target.value}))}/></label>
      <label><input type="checkbox" required checked={acquisition.confirm_unposted} onChange={e=>setAcquisition(old=>({...old,confirm_unposted:e.target.checked}))}/> I verified that this unit has not already been capitalised and the offset is appropriate.</label>
      <button disabled={busy||!acquisition.receipt_id||!acquisition.confirm_unposted||!rows.some(r=>String(r.id)===acquisition.receipt_id&&r.can_prepare===true)}>Prepare acquisition journal</button>
      <p>Next: General Manager approves the asset-acq journal in Journal Register; Financial Manager posts it. The asset then appears in the Fixed Asset Register.</p>
    </form>}
    {section==='fixed_assets' && <AssetSchedule rows={rows} start={start} end={end}/>} 
    {section==='asset_register' && role==='financial manager' && <form className="fr-action-form" onSubmit={e=>{e.preventDefault();void mutate(()=>createBackendRecord(root+'/assets',asset))}}>
      <h2 className="font-semibold">Register verified opening asset</h2>
      <label>Category <select value={asset.category} onChange={e=>{const c=assetCategories.find(r=>r[0]===e.target.value);setAsset({...asset,category:e.target.value,annual_rate:c?.[2]||'0'})}}>{assetCategories.map(([k,n,r])=><option key={k} value={k}>{n} ({r}%)</option>)}</select></label>
      {(['tag','name','opening_date','cost','opening_depreciation','residual_value','annual_rate','cost_account','accumulated_account','expense_account','evidence'] as const).map(k=><label key={k} className="block">{k.replace(/_/g,' ')} <input required value={asset[k]} type={k==='opening_date'?'date':'text'} onChange={e=>setAsset({...asset,[k]:e.target.value})}/></label>)}
      <p>Confirm the policy and account codes. Registration does not create an opening journal.</p>
      <button disabled={busy}>Register asset</button>
    </form>}
    {section==='asset_register' && rows.length>0 && <div className="fr-action-form"><h2>Prepare next monthly depreciation</h2>{rows.map(r=><div key={String(r.id)}>{cell(r.tag)} · {cell(r.next_month_end)} <button disabled={busy||Boolean(r.pending_journal)||!r.next_month_end} onClick={()=>void mutate(()=>runBackendAction(root+'/assets',String(r.id),'depreciation',{period_end:String(r.next_month_end)}))}>{r.pending_journal?'Journal pending':'Prepare depreciation'}</button></div>)}<p>Approve and post prepared depreciation in the journal register.</p></div>}
    {section==='reconciliations' && ['cost controller','financial manager'].includes(role) && <form className="fr-action-form" onSubmit={e=>{e.preventDefault();void mutate(()=>createBackendRecord(root+'/reconciliations',recon))}}>
      <h2 className="font-semibold">Prepare reconciliation evidence</h2>
      <label>Ledger account code <input required value={recon.account_code} onChange={e=>setRecon({...recon,account_code:e.target.value})}/></label>
      <label>As of <input required type="date" value={recon.as_of} onChange={e=>setRecon({...recon,as_of:e.target.value})}/></label>
      <label>Source <select value={recon.source_type} onChange={e=>setRecon({...recon,source_type:e.target.value})}>{['bank','cash','inventory','supplier','customer','payroll','other'].map(k=><option key={k}>{k}</option>)}</select></label>
      <label>Supporting balance <input required inputMode="decimal" value={recon.source_balance} onChange={e=>setRecon({...recon,source_balance:e.target.value})}/></label>
      <label>Evidence / statement reference <textarea required value={recon.evidence} onChange={e=>setRecon({...recon,evidence:e.target.value})}/></label>
      <p>Use positive normal balances (debit for assets, credit for liabilities and equity). Evidence is manually entered and must be independently checked.</p>
      <button disabled={busy}>Prepare reconciliation</button>
    </form>}
    {section==='reconciliations' && rows.some(r=>r.status==='awaiting_review') && ['financial manager','general manager'].includes(role) && <div className="fr-action-form"><h2>Awaiting independent confirmation</h2>{rows.filter(r=>r.status==='awaiting_review').map(r=><div key={String(r.id)}>{cell(r.account)} · {cell(r.as_of)} · {cell(r.evidence)} <button disabled={busy} onClick={()=>void mutate(()=>runBackendAction(root+'/reconciliations',String(r.id),'confirm'))}>Confirm evidence reviewed</button></div>)}</div>}
    {section==='day_close'&&<div className="fr-action-form"><h2>Native outlet Close Day</h2><p>Current Kampala business date only. Review physical cash counts, posted journals and unresolved orders before management sign-off.</p>{rows.map(row=><article key={String(row.outlet_id)} className="fr-document"><h3>{String(row.outlet)} · {String(row.business_date)} · {String(row.status)}</h3><p>Cash sales UGX {display(row.cash_sales)} · Refunds UGX {display(row.cash_refunds)} · Deposits UGX {display(row.cash_deposits)}</p><p>Net sales excluding tax UGX {display(row.net_sales_excluding_tax)} · Tax UGX {display(row.net_tax)}</p><p>Expected UGX {display(row.expected_cash)} · Counted UGX {display(row.counted_cash)} · Variance UGX {display(row.cash_variance)}</p>{(Array.isArray(row.blockers)?row.blockers:[]).map((item,i)=><p key={i}>{String(item)}</p>)}{(Array.isArray(row.tills)?row.tills as Row[]:[]).map(till=><p key={String(till.session)}>Till {String(till.session)} · {String(till.status)} · Counted {display(till.counted_cash)} · Variance {display(till.variance)} · {String(till.note||'')}</p>)}{role==='general manager'&&row.can_close===true&&<button type="button" disabled={busy} onClick={async ()=>{const note=(await promptAction('Record reconciliation sign-off (12+ characters)'));if(note&&note.trim().length>=12&&(await confirmAction('Permanently close this outlet for this date?')))void mutate(()=>runBackendAction(root+'/day-close',String(row.outlet_id),'close',{fingerprint:row.fingerprint,note:note.trim()}))}}>Close Day</button>}</article>)}</div>}
    {section==='deposits'&&role==='financial manager'&&<div className="fr-action-form"><h2>Allocate posted reservation advances</h2><p>Apply only to a matching posted receivable. Independent approval and posting remain required.</p>{rows.filter(r=>r.journal_status==='posted'&&Number(r.available)>0).map(r=><div key={String(r.id)}>{cell(r.reference)} · UGX {cell(r.available)} <button type="button" disabled={busy} onClick={()=>void mutate(async()=>{
      const options=await readBackendRecords(root+'/deposits/'+String(r.id)+'/options')
      if(!options.length)throw new Error('No eligible posted receivables for this reservation.')
      const choice=(await promptAction('Select receivable number:\n'+options.map((row,i)=>String(i+1)+'. '+String(row.reference)+' — UGX '+String(row.available)).join('\n')))
      const target=options[Number(choice)-1]
      if(!choice||!target)return
      const amount=(await promptAction('Amount to allocate (UGX)'))
      const note=(await promptAction('Allocation evidence (8+ characters)'))
      if(!amount||!note||note.trim().length<8||Number(amount)<=0)return
      if(!(await confirmAction('Prepare this noncash allocation? No new payment will be collected.')))return
      await runBackendAction(root+'/deposits',String(r.id),'allocate',{charge:String(target.id),amount,note:note.trim(),request_id:crypto.randomUUID()})
    })}>Allocate deposit</button></div>)}</div>}
    {section==='item_returns'&&role==='general manager'&&<div className="fr-action-form"><h2>Independent item refund review</h2><p>Verify original line, physical disposition and tax evidence. No stock recovery or cash transfer occurs at approval.</p>{rows.filter(r=>r.status==='pending'||r.status==='approved').map(r=><div key={String(r.id)}>{cell(r.receipt)} · {cell(r.item)} × {cell(r.quantity)} · UGX {cell(r.amount)} · {cell(r.disposition)} · {cell(r.reason)} {(['approve','reject'] as const).filter(action=>action==='reject'||r.status==='pending').map(decision=><button type="button" key={decision} disabled={busy} onClick={async ()=>{const note=(await promptAction('Record independent review evidence (12+ characters)'));if(note&&note.trim().length>=12)void mutate(()=>runBackendAction(root+'/item-returns',String(r.id),'review',{decision,note:note.trim()}))}}>{decision==='approve'?'Approve item refund':'Reject / revoke'}</button>)}</div>)}</div>}
    {section==='cash_reversals'&&role==='general manager'&&<div className="fr-action-form"><h2>Independent cash refund review</h2><p>Review original receipt, guest evidence and approved tax policy. Approval does not transfer funds; cashier records the physical payout.</p>{rows.filter(r=>r.status==='pending'||r.status==='approved').map(r=><div key={String(r.id)}>{cell(r.receipt)} · UGX {cell(r.amount)} {(['approve','reject'] as const).filter(action=>action==='reject'||r.status==='pending').map(decision=><button type="button" key={decision} disabled={busy} onClick={async ()=>{const note=(await promptAction('Record supporting evidence or rejection reason (12+ characters)'));if(note&&note.trim().length>=12)void mutate(()=>runBackendAction(root+'/cash-reversals',String(r.id),'review',{decision,note:note.trim()}))}}>{decision==='approve'?'Approve refund':'Reject / revoke'}</button>)}</div>)}</div>}
    {section==='pos_authorizations' && role==='financial manager' && <form className="fr-action-form" onSubmit={e=>{e.preventDefault();void mutate(()=>createBackendRecord(root+'/pos-authorizations',{...authorization,customer_id:authorization.customer_id||null,funding_journal_id:authorization.funding_journal_id||null}))}}>
      <h2>Prepare settlement authorization</h2>
      <label>Method<select value={authorization.method} onChange={e=>setAuthorization({...authorization,method:e.target.value})}>{['event_charge','house_use','meal_plan','complimentary'].map(k=><option key={k} value={k}>{k.replace(/_/g,' ')}</option>)}</select></label>
      {(['label','outlet','customer_id','account_code','funding_journal_id','limit','starts_on','ends_on','evidence'] as const).map(k=><label key={k}>{k.replace(/_/g,' ')}<input required={!['customer_id','funding_journal_id'].includes(k)} type={k.endsWith('_on')?'date':'text'} value={authorization[k]} onChange={e=>setAuthorization({...authorization,[k]:e.target.value})}/></label>)}
      <p>Use approved outlet and customer UUIDs; meal plan requires a posted funding journal. General Manager must independently approve.</p><button disabled={busy}>Prepare authorization</button>
    </form>}
    {section==='pos_authorizations' && role==='general manager' && <div className="fr-action-form"><h2>Review settlement authorizations</h2>{rows.filter(r=>r.status==='draft'||r.status==='approved').map(r=><div key={String(r.id)}>{cell(r.label)} · UGX {cell(r.limit)} <button type="button" disabled={busy} onClick={async ()=>{if((await confirmAction('Confirm authorization action after reviewing evidence?')))void mutate(()=>runBackendAction(root+'/pos-authorizations',String(r.id),r.status==='draft'?'approve':'close'))}}>{r.status==='draft'?'Approve':'Close'}</button></div>)}</div>}
    {section==='electronic_evidence' && ['financial manager','general manager'].includes(role)&&<button type="button" className="mc-secondary" onClick={()=>app.navTo('electronic-clearing','Electronic Clearing')}>Open Electronic Clearing Centre</button>}
    {section==='electronic_evidence' && role==='financial manager' && <div className="fr-action-form"><h2>Independent provider statement review</h2><p>Match only after inspecting the actual provider or bank statement. Reject only when no funds were received. Matching alone does not settle a bill or post money. For enabled channels, the original cashier can record the matched settlement; management approval and Finance posting are still required.</p>{rows.filter(r=>r.status==='pending').map(r=><div key={String(r.id)}>{cell(r.check_reference)} · {cell(r.reference)} · UGX {cell(r.amount)} {r.provider_request&&<><span> · MTN {cell(r.provider_status)}</span>{!['successful','failed'].includes(String(r.provider_status))&&<button type="button" disabled={busy} onClick={()=>void mutate(()=>runBackendAction(root+'/electronic-evidence',String(r.id),'provider-status',{}))}>Verify MTN status</button>}</>}{(['matched','rejected'] as const).filter(decision=>!r.provider_request||(r.provider_status==='successful'&&decision==='matched')).map(decision=><button key={decision} type="button" disabled={busy} onClick={async ()=>{const note=(await promptAction(decision==='matched'?'Enter the independently checked statement reference (at least 12 characters)':'Explain why no funds were received (at least 12 characters)'));if(note&&note.trim().length>=12)void mutate(()=>runBackendAction(root+'/electronic-evidence',String(r.id),'review',{decision,note:note.trim()}))}}>{decision==='matched'?'Match statement':'Reject evidence'}</button>)}</div>)}</div>}
    {section==='accounts' && ['financial manager','general manager'].includes(role) && <button type="button" className="mc-secondary" onClick={()=>app.navTo('chart-centre','Chart of Accounts')}>Open Chart of Accounts Centre</button>}
    {section==='accounts' && role==='financial manager' && <form className="fr-action-form" onSubmit={e=>{e.preventDefault();void mutate(()=>createBackendRecord(root+'/accounts',account))}}>
      <h2 className="font-semibold">Create ledger account</h2>
      <label>Code <input required maxLength={50} value={account.code} onChange={e=>setAccount({...account,code:e.target.value})}/></label>
      <label>Name <input required value={account.name} onChange={e=>setAccount({...account,name:e.target.value})}/></label>
      <label>Type <select value={account.kind} onChange={e=>setAccount({...account,kind:e.target.value,is_cash:false})}>{['asset','liability','equity','revenue','expense'].map(k=><option key={k}>{k}</option>)}</select></label>
      <label>Report group <input required value={account.report_group} onChange={e=>setAccount({...account,report_group:e.target.value})}/></label>
      <label><input type="checkbox" disabled={account.kind!=='asset'} checked={account.is_cash} onChange={e=>setAccount({...account,is_cash:e.target.checked})}/> Cash equivalent</label>
      <button disabled={busy}>Create account</button>
    </form>}
    {section==='journals' && <form className="fr-action-form" onSubmit={e=>{e.preventDefault();void mutate(()=>createBackendRecord(root+'/journals',{...journal,lines}))}}>
      <h2 className="font-semibold">Prepare reconciliation journal</h2>
      <label>Unique source reference <input required value={journal.source_key} onChange={e=>setJournal({...journal,source_key:e.target.value})}/></label>
      <label>Business date <input type="date" required value={journal.business_date} onChange={e=>setJournal({...journal,business_date:e.target.value})}/></label>
      <label>Evidence / reason <textarea required value={journal.evidence} onChange={e=>setJournal({...journal,evidence:e.target.value})}/></label>
      <label><input type="checkbox" checked={journal.is_opening} onChange={e=>setJournal({...journal,is_opening:e.target.checked,cash_activity:''})}/> Verified opening balance</label>
      <label>Cash activity <select disabled={journal.is_opening} value={journal.cash_activity} onChange={e=>setJournal({...journal,cash_activity:e.target.value})}>{['','operating','investing','financing','internal_transfer'].map(k=><option key={k} value={k}>{k||'Non-cash'}</option>)}</select></label>
      {lines.map((line,i)=><div key={i} className="flex flex-wrap gap-2">{(['account','debit','credit'] as const).map(k=><label key={k}>{k}<input required value={line[k]} inputMode={k==='account'?'text':'decimal'} onChange={e=>setLines(old=>old.map((r,j)=>j===i?{...r,[k]:e.target.value}:r))}/></label>)}<button type="button" disabled={lines.length<=2} onClick={()=>setLines(old=>old.filter((_,j)=>j!==i))}>Remove line</button></div>)}
      <button type="button" disabled={lines.length>=200} onClick={()=>setLines([...lines,{account:'',debit:'0',credit:'0'}])}>Add line</button>
      <button disabled={busy}>Prepare journal</button>
    </form>}
    {data.notices?.map((n,i)=><p key={i} className="fr-reconciliation-note">{cell(n.label)}</p>)}
    {rows.length>0 && !['profit_and_loss','hotel_profitability','hotel_department_profitability','hotel_budgets','balance_sheet','cash_flow_indirect','cash_flow','fixed_assets'].includes(section) && <div className="axis-finance-register"><div className="fr-data-table axis-finance-table"><table><thead><tr>{columns.map(c=><th className={isFinancialAmountColumn(c)?'axis-amount-cell':undefined} key={c}>{c.replace(/_/g,' ')}</th>)}{section==='journals'&&<th>Action</th>}</tr></thead><tbody>{rows.map((r,i)=><tr className={i>=tableWindow.from-1&&i<tableWindow.to?'axis-visible-register-row':'axis-hidden-register-row'} key={String(r.id||i)}>{columns.map(c=><td className={isFinancialAmountColumn(c)?'axis-amount-cell':undefined} key={c}>{c==='status' ? <span className={['variance','stale'].includes(String(r[c]))?'fr-status-bad':r[c]==='confirmed'?'fr-status-good':''}>{cell(r[c]).replace(/_/g,' ')}</span> : isFinancialAmountColumn(c)?display(r[c]):cell(r[c])}</td>)}{section==='journals'&&<td>{role==='general manager'&&r.status==='draft'&&<button disabled={busy} onClick={()=>void mutate(()=>runBackendAction(root+'/journals',String(r.id),'approve'))}>Approve</button>}{role==='financial manager'&&r.status==='approved'&&<button disabled={busy} onClick={()=>void mutate(()=>runBackendAction(root+'/journals',String(r.id),'post'))}>Post</button>}</td>}</tr>)}</tbody></table></div><RegisterPager window={tableWindow} onPage={setTablePage} disabled={busy}/></div>}
    {!['pos_sales','bank_statements','payroll_accruals','period_close','event_finance'].includes(section) && !rows.length && !busy && !error && <p className="fr-empty">{loadedAt?'No primary report records returned for the selected period.':'No report loaded.'}</p>}
  </section>
}
