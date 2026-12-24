import { useEffect, useMemo, useState, type CSSProperties } from 'react'
import { Icon } from '../components/Icon'
import RecordDetailDrawer from '../components/RecordDetailDrawer'
import { canViewReport } from '../lib/access'
import './report-browse.css'
import { errorMessage, fetchOperationalReport, isOperationalReport } from '../lib/api'
import { reports, type EntityKey } from '../lib/data'
import { buildOperationalReport, buildReport, presentReport, summaryGroupOptions, expiryPalette, reportVisualPalette } from '../lib/reports'
import { useApp } from '../state/AppContext'
import { reportPreferenceKey,readReportPreferences,updateReportPreferences,emptyReportPreferences,type SavedCriteria,type ReportPreferences } from '../lib/reportPreferences'

const exportBtn: CSSProperties = {
  display: 'flex', alignItems: 'center', gap: 7, height: 38, padding: '0 14px', border: '1px solid var(--border)',
  cursor: 'pointer', background: 'var(--surface)', color: 'var(--text)', borderRadius: 8, font: 'inherit',
  fontSize: 12, fontWeight: 700,
}

const filterChip: CSSProperties = {
  display: 'flex', alignItems: 'center', gap: 7, minHeight: 34, padding: '0 10px', border: '1px solid var(--border)',
  borderRadius: 7, background: 'var(--surface)', fontSize: 11.5, fontWeight: 650, color: 'var(--text-muted)',
}

function reportScope(role: string, branch: string) {
  const key = role.trim().toLowerCase()
  if (key === 'department head') return `My department${branch ? ` · ${branch}` : ''}`
  if (key === 'store keeper') return `Assigned stores${branch ? ` · ${branch}` : ''}`
  if (key === 'cost controller') return `Cost Control${branch ? ` · ${branch}` : ''}`
  if (key === 'system administrator') return branch || 'Permitted properties'
  return branch || 'Current property'
}

function safeFilename(value: string) {
  return value.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'report'
}

function inputDate(value: Date) {
  const year = value.getFullYear()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function dateStamp() { return inputDate(new Date()) }

export default function ReportView({ selectedReportId }: { selectedReportId?: string } = {}) {
  const app = useApp()
  const [store, setStore] = useState('')
  const [category, setCategory] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [item, setItem] = useState('')
  const [department, setDepartment] = useState('')
  const [employee, setEmployee] = useState('')
  const [supplier, setSupplier] = useState('')
  const [documentType, setDocumentType] = useState('')
  const [actionType, setActionType] = useState('')
  const [reportStatus, setReportStatus] = useState('')
  const [valueMin, setValueMin] = useState('')
  const [page, setPage] = useState(1)
  const [searchDraft, setSearchDraft] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [mode, setMode] = useState<'detail' | 'summary'>('detail')
  const [groupIndex, setGroupIndex] = useState(-1)
  const [filtersOpen, setFiltersOpen] = useState(true)
  const [refreshKey, setRefreshKey] = useState(0)
  const [livePayload, setLivePayload] = useState<Record<string, unknown>>({})
  const [liveLoading, setLiveLoading] = useState(false)
  const [liveError, setLiveError] = useState('')
  const [selectedReportRow, setSelectedReportRow] = useState<Record<string, unknown> | null>(null)

  const [prefState,setPrefState]=useState<{key:string;preferences:ReportPreferences}>({key:'',preferences:emptyReportPreferences()})
  const [prefNotice,setPrefNotice]=useState('')
  const reportId = selectedReportId || app.reportId || 'valuation'
  const authorized = Boolean((selectedReportId || app.reportId) && canViewReport(app.user, reportId))
  const prefKey=reportPreferenceKey(app.user.id,app.user.role,app.currentBranch || app.user.branchId || 'all-permitted')
  const preferences=prefState.key===prefKey?prefState.preferences:emptyReportPreferences()
  useEffect(()=>{
    setPrefNotice('')
    if(!authorized||!prefKey){setPrefState({key:prefKey,preferences:emptyReportPreferences()});return}
    const result=updateReportPreferences(prefKey,old=>({...old,recent:[reportId,...old.recent.filter(id=>id!==reportId)]}))
    setPrefState({key:prefKey,preferences:result.preferences})
  },[authorized,prefKey,reportId])
  const editPreferences=(edit:(old:ReportPreferences)=>ReportPreferences,message:string)=>{
    const result=updateReportPreferences(prefKey,edit)
    setPrefState({key:prefKey,preferences:result.preferences})
    setPrefNotice(result.persisted?message:'Browser storage unavailable; preferences cannot be saved.')
  }
  const reportDefinition = reports.find((entry) => entry.id === reportId)
  const operationalReportId = isOperationalReport(reportId) ? reportId : null
  const live = Boolean(operationalReportId)
  const branchId = String(app.data.branches.find((row) => row.name === app.currentBranch)?.id || '')
  const selectedStoreName = String(app.data.locations.find((row) => String(row.id) === store)?.name || '')
  const selectedCategoryName = String(app.data.categories.find((row) => String(row.id) === category)?.name || '')

  const filteredData = useMemo(() => {
    const next = { ...app.data }
    const inDateRange = (row: Record<string, any>) => {
      const value = String(row.date || row.expiry || row.required_date || '')
      return (!dateFrom || !value || value >= dateFrom) && (!dateTo || !value || value <= dateTo)
    }
    ;(['balances', 'ledgers', 'batches', 'reorderRules'] as const).forEach((key) => {
      next[key] = app.data[key].filter((row) => (!store || row.store === selectedStoreName) && (!category || row.category === selectedCategoryName) && inDateRange(row))
    })
    ;(['requisitions', 'orders', 'grns', 'storeRequisitions', 'stockIssues', 'storeReturns', 'supplierReturns'] as const).forEach((key) => {
      next[key] = app.data[key].filter(inDateRange)
    })
    return next
  }, [app.data, category, dateFrom, dateTo, selectedCategoryName, selectedStoreName, store])

  useEffect(() => {
    setPage(1)
    setLivePayload({})
    setLiveError('')
    setLiveLoading(false)
    setSelectedReportRow(null)
    if (!authorized || !operationalReportId) return
    if (reportId === 'movement' && !item) return
    let active = true
    setLiveLoading(true)
    void fetchOperationalReport(operationalReportId, {
      branch: branchId, store, category, item, dateFrom, dateTo, department, employee, supplier,
      documentType, actionType, status: reportStatus, valueMin,
    }).then((payload) => {
      if (active) setLivePayload(payload)
    }).catch((reason) => {
      if (active) setLiveError(errorMessage(reason))
    }).finally(() => {
      if (active) setLiveLoading(false)
    })
    return () => { active = false }
  }, [actionType, authorized, branchId, category, dateFrom, dateTo, department, documentType, employee, item, operationalReportId, refreshKey, reportId, reportStatus, store, supplier, valueMin])

  const registerReport = operationalReportId ? buildOperationalReport(operationalReportId, livePayload) : buildReport(reportId, filteredData)
  const sourceReport = operationalReportId && Array.isArray(livePayload.detail_columns)
    ? buildOperationalReport(operationalReportId, {title: registerReport.title, subtitle: registerReport.subtitle + ' · Detailed records', notice: livePayload.notice, columns: livePayload.detail_columns, results: livePayload.detail_results})
    : registerReport
  const groupOptions = summaryGroupOptions(sourceReport)
  const groupValue = groupOptions.some(option => option.index === groupIndex) ? groupIndex : (reportId === 'aging' ? groupOptions.find(option=>option.label==='Status')?.index : undefined) ?? groupOptions[0]?.index ?? -1
  const report = presentReport(sourceReport, reportId, searchQuery, mode, groupValue)
  useEffect(() => {
    setStore('');setCategory('');setDateFrom('');setDateTo('');setItem('');setDepartment('');setEmployee('');setSupplier('');
    setDocumentType('');setActionType('');setReportStatus('');setValueMin('');setSearchDraft('');setSearchQuery('');setMode('detail');setGroupIndex(-1);setPage(1)
  }, [reportId,prefKey])
  const pageSize = 25
  const pageCount = Math.max(1, Math.ceil(report.rows.length / pageSize))
  const visibleRows = report.rows.slice((page - 1) * pageSize, page * pageSize)

  const controlReport = ['dailyActivities', 'pendingActions', 'exceptions', 'userActivity', 'stockMovementControl', 'approvalTrail', 'directWorkspace', 'supplierPriceChanges', 'managementSummary'].includes(reportId)
  const storeReports = ['consumptionVariance', 'stockLossExceptions', 'issueDeviation', 'issueDeviationReason', 'requestTransfer', 'monthlyStoreBalance', 'dailyOutOfStock', 'stockForecast', 'articleDocumentHistory', 'bookingJournal', 'stockCover', 'stockTakeLinewise', 'usageStatistics', 'departmentRequests', 'storeIssues', 'purchaseOrders', 'goodsReceipts', 'valuation', 'lowstock', 'movement', 'aging', 'consumption', 'stockMovementControl', 'reorderProposal', 'abcAnalysis', 'receiptsJournal', 'articlePotentialUsage', 'requirementsUsage', 'costOfSalesLocation', 'warehouseStatistics', 'costCenterComparison', 'majorGroupLists', 'salesOverview', 'salesStatistics', 'salesActivity', 'menuEngineering', 'dailyFood', 'groupAnalysis', 'fbResult', 'monthlyReport']
  const categoryReports = ['issueDeviation', 'issueDeviationReason', 'requestTransfer', 'dailyOutOfStock', 'stockForecast', 'stockCover', 'articleDocumentHistory', 'bookingJournal', 'usageStatistics', 'valuation', 'lowstock', 'aging', 'consumption', 'stockMovementControl', 'supplierPriceChanges', 'purchasePrices', 'purchaseStatisticsItem', 'abcAnalysis', 'priceVariance', 'salesStatistics', 'articlePotentialUsage']
  const dateReports = ['consumptionVariance', 'stockLossExceptions', 'menuCostIntelligence', 'supplierDeliveryPerformance', 'supplierOrderPriceTrend', 'issueDeviation', 'issueDeviationReason', 'requestTransfer', 'monthlyStoreBalance', 'articleDocumentHistory', 'bookingJournal', 'stockTakeLinewise', 'usageStatistics', 'consumptionInventory', 'fbBudget', 'departmentRequests', 'storeIssues', 'purchaseRequisitions', 'purchaseOrders', 'goodsReceipts', 'movement', 'aging', 'procurement', 'consumption', 'dailyActivities', 'pendingActions', 'exceptions', 'userActivity', 'stockMovementControl', 'approvalTrail', 'directWorkspace', 'supplierPriceChanges', 'purchaseStatisticsItem', 'purchaseStatisticsSupplier', 'purchaseReceivingDeviation', 'receiptsJournal', 'supplierInvoices', 'salesOverview', 'salesStatistics', 'salesActivity', 'menuEngineering', 'costOfSalesLocation', 'costCenterComparison', 'dailyFood', 'groupAnalysis', 'fbResult', 'monthlyReport', 'lastEstimate']
  const itemReports = ['consumptionVariance', 'stockLossExceptions', 'aging', 'issueDeviation', 'issueDeviationReason', 'requestTransfer', 'dailyOutOfStock', 'stockForecast', 'stockCover', 'articleDocumentHistory', 'bookingJournal', 'usageStatistics', 'movement', 'consumption', 'stockMovementControl', 'supplierPriceChanges', 'purchasePrices', 'purchaseStatisticsItem', 'reorderProposal', 'priceVariance', 'salesStatistics', 'articlePotentialUsage', 'menuEngineering']
  const departmentFilterReports = ['issueDeviation', 'issueDeviationReason', 'requestTransfer', 'consumptionInventory', 'fbBudget', 'departmentRequests', 'storeIssues', 'purchaseRequisitions', 'purchaseOrders', 'goodsReceipts', 'dailyActivities', 'pendingActions', 'exceptions', 'userActivity', 'approvalTrail', 'directWorkspace']
  const employeeFilterReports = ['dailyActivities', 'userActivity', 'stockMovementControl', 'approvalTrail', 'supplierPriceChanges']
  const supplierFilterReports = ['supplierDeliveryPerformance', 'supplierOrderPriceTrend', 'purchaseOrders', 'goodsReceipts', 'pendingActions', 'exceptions', 'directWorkspace', 'supplierPriceChanges', 'purchasePrices', 'purchaseStatisticsItem', 'purchaseStatisticsSupplier', 'purchaseReceivingDeviation', 'receiptsJournal', 'supplierInvoices']
  const statusFilterReports = ['aging', 'departmentRequests', 'purchaseRequisitions', 'purchaseOrders', 'goodsReceipts', 'dailyActivities', 'pendingActions', 'exceptions', 'userActivity', 'stockMovementControl', 'approvalTrail', 'directWorkspace', 'supplierPriceChanges']
  const documentFilterReports = ['dailyActivities', 'pendingActions', 'exceptions', 'userActivity', 'stockMovementControl', 'approvalTrail', 'directWorkspace', 'supplierPriceChanges']
  const supportsStore = storeReports.includes(reportId)
  const supportsCategory = categoryReports.includes(reportId)
  const supportsDates = dateReports.includes(reportId)
  const supportsItem = itemReports.includes(reportId)
  const supportsDepartment = departmentFilterReports.includes(reportId)
  const supportsEmployee = employeeFilterReports.includes(reportId)
  const supportsSupplier = supplierFilterReports.includes(reportId)
  const supportsStatus = statusFilterReports.includes(reportId)
  const supportsDocumentFilters = documentFilterReports.includes(reportId)
  const supportsValueMinimum = controlReport && reportId !== 'managementSummary'
  const controlRows = Array.isArray(livePayload.results) ? livePayload.results as Record<string, any>[] : []
  const controlValues = (key: string) => Array.from(new Set(controlRows.map((row) => String(row[key] || '')).filter(Boolean))).sort()
  const activeFilterCount = [dateFrom, dateTo, store, category, item, department, employee, supplier, documentType, actionType, reportStatus, valueMin, searchQuery].filter(Boolean).length
  const needsItem = reportId === 'movement' && !item
  const emptyMessage = needsItem ? 'Choose an Article to generate its stock card.' : liveError ? liveError : report.emptyDetail || 'No records match the selected criteria.'
  const scope = reportScope(app.user.role, app.currentBranch)
  const generatedAt = new Date()
  const baseFilename = `${safeFilename(report.title)}-${mode}-${dateStamp()}`

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  const clearFilters = () => {
    setStore(''); setCategory(''); setDateFrom(''); setDateTo(''); setItem(''); setDepartment('');
    setEmployee(''); setSupplier(''); setDocumentType(''); setActionType(''); setReportStatus(''); setValueMin(''); setSearchDraft(''); setSearchQuery(''); setPage(1)
  }

  const saveCriteria=()=>{
    const saved:SavedCriteria={store:supportsStore?store:'',category:supportsCategory?category:'',item:supportsItem?item:'',
      department:supportsDepartment?department:'',supplier:supportsSupplier?supplier:'',
      dateFrom:supportsDates?dateFrom:'',dateTo:supportsDates?dateTo:'',status:supportsStatus?reportStatus:'',
      documentType:supportsDocumentFilters?documentType:'',actionType:supportsDocumentFilters?actionType:'',
      valueMin:supportsValueMinimum?valueMin:'',mode,groupIndex:groupValue}
    editPreferences(old=>({...old,saved:{...old.saved,[reportId]:saved}}),'Criteria saved on this browser. Search text and employee selection are not stored.')
  }
  const loadCriteria=()=>{
    const saved=readReportPreferences(prefKey).saved[reportId]
    if(!saved){setPrefNotice('No saved criteria for this report.');return}
    // Saved IDs must still be within the current selection lists; never widen permissions.
    const permitted=(id:string,rows:{id?:unknown}[])=>rows.some(row=>String(row.id)===id)?id:''
    setStore(supportsStore?permitted(saved.store,app.data.locations):'')
    setCategory(supportsCategory?permitted(saved.category,app.data.categories):'')
    setItem(supportsItem?permitted(saved.item,app.data.items):'')
    setDepartment(supportsDepartment?permitted(saved.department,app.data.departments):'')
    setSupplier(supportsSupplier?permitted(saved.supplier,app.data.suppliers):'')
    setDateFrom(supportsDates?saved.dateFrom:'');setDateTo(supportsDates?saved.dateTo:'')
    setReportStatus(supportsStatus?saved.status:'');setDocumentType(supportsDocumentFilters?saved.documentType:'')
    setActionType(supportsDocumentFilters?saved.actionType:'');setValueMin(supportsValueMinimum?saved.valueMin:'')
    setEmployee('');setSearchDraft('');setSearchQuery('');setMode(saved.mode);setGroupIndex(saved.groupIndex);setPage(1)
    setPrefNotice('Saved criteria applied. Review dates and filters before exporting.')
  }
  const applyDatePreset = (preset: 'today' | 'week' | 'month') => {
    const today = new Date()
    const start = new Date(today)
    if (preset === 'week') {
      const day = today.getDay() || 7
      start.setDate(today.getDate() - day + 1)
    } else if (preset === 'month') {
      start.setDate(1)
    }
    setDateFrom(inputDate(start))
    setDateTo(inputDate(today))
    setPage(1)
  }

  const exportCsv = () => {
    const quote = (value: unknown) => `"${String(value ?? '').replace(/"/g, '""')}"`
    const csv = [report.columns.map((column) => quote(column.label)).join(','), ...report.rows.map((row) => row.cells.map((cell) => quote(cell.text)).join(',')), ...(report.hasTotals ? [report.totals.map(cell => quote(cell.text)).join(',')] : [])].join('\n')
    download(new Blob([`\ufeff${csv}`], { type: 'text/csv;charset=utf-8' }), `${baseFilename}.csv`)
  }

  const exportExcel = () => {
    const escape = (value: unknown) => String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    const metadataRows = [['Report', report.title], ['View', mode], ['Search', searchQuery || 'All matching records'], ['Prepared for', `${app.user.name} · ${app.user.role}`], ['Scope', scope], ['Generated', generatedAt.toLocaleString('en-UG')], ...(report.emptyDetail ? [['Reporting evidence',report.emptyDetail]] : []), []]
    const tones = Object.keys(reportVisualPalette)
    const styles = tones.map((status,index)=>'<Style ss:ID="Expiry'+index+'"><Font ss:Color="'+reportVisualPalette[status].color+'" ss:Bold="1"/><Interior ss:Color="'+reportVisualPalette[status].background+'" ss:Pattern="Solid"/></Style>').join('')
    const tableRows = [...metadataRows.map(row=>row.map(text=>({text,expiryTone:undefined as string|undefined}))), report.columns.map(column=>({text:column.label,expiryTone:undefined as string|undefined})), ...report.rows.map(row=>row.cells), ...(report.hasTotals ? [report.totals] : [])]
    const xml = `<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Styles>${styles}</Styles><Worksheet ss:Name="Report"><Table>${tableRows.map((row) => `<Row>${row.map((cell) => `<Cell${cell.expiryTone && tones.includes(cell.expiryTone) ? ` ss:StyleID="Expiry${tones.indexOf(cell.expiryTone)}"` : ""}><Data ss:Type="String">${escape(cell.text)}</Data></Cell>`).join('')}</Row>`).join('')}</Table></Worksheet></Workbook>`
    download(new Blob([xml], { type: 'application/vnd.ms-excel' }), `${baseFilename}.xls`)
  }

  const exportPdf = () => {
    const popup = window.open('', '_blank', 'width=1100,height=760')
    if (!popup) { app.showWorkflowAlert('PDF export blocked', 'Allow pop-ups for this site, then try again.', 'warning'); return }
    const escapeHtml = (value: unknown) => String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
    const head = report.columns.map((column) => `<th>${escapeHtml(column.label)}</th>`).join('')
    const body = [...report.rows.map(row => row.cells), ...(report.hasTotals ? [report.totals] : [])].map(cells => `<tr>${cells.map(cell => `<td${cell.expiryTone && reportVisualPalette[cell.expiryTone] ? ' style="color:'+reportVisualPalette[cell.expiryTone].color+';background:'+reportVisualPalette[cell.expiryTone].background+';font-weight:bold;print-color-adjust:exact;-webkit-print-color-adjust:exact"' : ''}>${escapeHtml(cell.text)}</td>`).join('')}</tr>`).join('')
    const criteria = [dateFrom ? `From ${dateFrom}` : '', dateTo ? `To ${dateTo}` : '', selectedStoreName ? `Store: ${selectedStoreName}` : '', selectedCategoryName ? `Category: ${selectedCategoryName}` : '', searchQuery ? `Search: ${searchQuery}` : '', `View: ${mode}`].filter(Boolean).join(' · ') || 'Current report scope'
    const controlledNote = reportId === 'purchaseOrders' ? '<div class="notice"><strong>Controlled LPO copies:</strong> The register records the controlled-copy position of each LPO. Printing or downloading an individual LPO continues to issue <strong>ORIGINAL COPY</strong> first and <strong>COPY OF ORIGINAL</strong> thereafter.</div>' : ''
    popup.document.write(`<html><head><title>${escapeHtml(report.title)}</title><style>@page{size:A4 landscape;margin:10mm}*{box-sizing:border-box}body{margin:0;color:#111827;font-family:Arial,sans-serif;font-size:8.5pt}header{display:flex;justify-content:space-between;gap:24px;padding-bottom:10px;border-bottom:2px solid #111827}h1{margin:0;font-size:17pt;letter-spacing:-.2px}p{margin:4px 0 0;color:#4b5563}.meta{text-align:right;color:#4b5563;font-size:7.8pt;line-height:1.5}.criteria{margin:10px 0;color:#374151;font-size:8pt}.notice{margin:0 0 10px;padding:7px 9px;border:1px solid #d1d5db;background:#f9fafb;font-size:7.8pt;line-height:1.4}table{border-collapse:collapse;width:100%;table-layout:auto}tr{break-inside:avoid}th,td{border:1px solid #cbd5e1;padding:5px 6px;text-align:left;vertical-align:top;word-break:break-word}th{background:#f3f4f6;text-transform:uppercase;font-size:7pt;letter-spacing:.2px}footer{margin-top:10px;padding-top:6px;border-top:1px solid #e5e7eb;color:#6b7280;font-size:7pt;display:flex;justify-content:space-between}.internal{font-weight:700;color:#374151}</style></head><body><header><div><h1>${escapeHtml(report.title)}</h1><p>${escapeHtml(report.subtitle)}</p></div><div class="meta"><strong>${escapeHtml(app.currentBranch || 'Hotel Management System')}</strong><br>Prepared for ${escapeHtml(app.user.name)} · ${escapeHtml(app.user.role)}<br>${escapeHtml(generatedAt.toLocaleString('en-UG'))}</div></header><div class="criteria"><strong>Scope:</strong> ${escapeHtml(scope)} · <strong>Criteria:</strong> ${escapeHtml(criteria)} · <strong>Records:</strong> ${report.rows.length}</div>${controlledNote}${report.emptyDetail ? `<div class="notice">${escapeHtml(report.emptyDetail)}</div>` : ''}<table><thead><tr>${head}</tr></thead><tbody>${body || `<tr><td colspan="${report.columns.length}">No records match the selected criteria.</td></tr>`}</tbody></table><footer><span class="internal">Internal report</span><span>${escapeHtml(report.title)} · Generated by Hotel Management System</span></footer><script>window.onload=()=>window.print()</script></body></html>`)
    popup.document.close()
  }

  const drillIntoSource = () => {
    if (!selectedReportRow) return
    const type = String(selectedReportRow.drilldown_type || '')
    const sourceId = String(selectedReportRow.drilldown_id || '')
    if (!sourceId) return
    const entities: Record<string, EntityKey> = {
      requisitions: 'requisitions', orders: 'orders', grns: 'grns', inspections: 'inspections', supplierItems: 'supplierItems',
      'store-requisitions': 'storeRequisitions', stock_issue: 'stockIssues', store_return: 'storeReturns', supplier_return: 'supplierReturns', goods_receipt: 'grns',
    }
    const entity = entities[type]
    if (entity) app.openDetail(entity, sourceId, 'reports')
  }

  if (!selectedReportId && !app.reportId) return null

  if (!authorized) {
    return (
      <div className="enterprise-workspace report-view-screen">
        <button onClick={app.backFromReport} className="report-back-button"><Icon name="arrow_back" size={18} />All reports</button>
        <div className="report-access-restricted">
          <span><Icon name="lock" size={21} /></span>
          <h2>Report access restricted</h2>
          <p>This report is outside the reporting scope assigned to your role.</p>
        </div>
      </div>
    )
  }

  const canOpenSource = Boolean(selectedReportRow?.drilldown_id && selectedReportRow?.drilldown_type && ['requisitions', 'orders', 'grns', 'inspections', 'supplierItems', 'store-requisitions', 'stock_issue', 'store_return', 'supplier_return', 'goods_receipt'].includes(String(selectedReportRow.drilldown_type)))

  return (
    <div className="enterprise-workspace report-view-screen">
      <button onClick={app.backFromReport} className="report-back-button"><Icon name="arrow_back" size={18} />All reports</button>

      <header className="report-view-header">
        <div>
          <div className="report-view-eyebrow">{app.user.role} · {scope}</div>
          <h1>{report.title}</h1>
          <p>{report.subtitle}</p>
          <div className="report-view-meta"><span>{report.rows.length} record{report.rows.length === 1 ? '' : 's'}</span>{live && <span className="report-live-status"><i />Live report</span>}</div>
        </div>
        <div className="report-export-actions">
          {prefKey && <button type="button" style={exportBtn} aria-pressed={preferences.favorites.includes(reportId)} onClick={()=>editPreferences(old=>({...old,favorites:old.favorites.includes(reportId)?old.favorites.filter(id=>id!==reportId):[...old.favorites,reportId]}),preferences.favorites.includes(reportId)?'Removed from favourites.':'Added to favourites.')}><Icon name={preferences.favorites.includes(reportId)?'star':'star_border'} size={16}/>{preferences.favorites.includes(reportId)?'Favourite':'Add favourite'}</button>}
          <button disabled={liveLoading || Boolean(liveError)} onClick={exportPdf} style={exportBtn}><Icon name="picture_as_pdf" size={16} />PDF</button>
          <button disabled={liveLoading || Boolean(liveError)} onClick={exportExcel} style={exportBtn}><Icon name="table_view" size={16} />Excel</button>
          <button disabled={liveLoading || Boolean(liveError)} onClick={exportCsv} style={exportBtn}><Icon name="download" size={16} />CSV</button>
        </div>
      </header>

      {reportDefinition?.controlledDocument === 'lpo' && <ReportNotice icon="verified" title="Controlled LPO output" text="The register shows the controlled-copy position. Open an LPO to issue its controlled document; the first controlled output remains ORIGINAL COPY and later outputs remain COPY OF ORIGINAL." />}
      {reportDefinition?.controlledDocument === 'grn' && <ReportNotice icon="description" title="GRN source document" text="Receipt and posting remain separate states. Open the GRN source record for the approved document." />}
      {report.emptyDetail && <ReportNotice icon="info" title="Reporting status" text={report.emptyDetail} />}

      {prefNotice && <p role="status" style={{color:'var(--text-muted)',fontSize:12,margin:'6px 0'}}>{prefNotice}</p>}
      <section className="report-filter-shell">
        <div className="report-filter-toolbar" style={{ flexWrap: 'wrap', gap: 8 }}>
          <form style={{display:'flex',gap:6,alignItems:'center',flex:'1 1 250px'}} onSubmit={event => {event.preventDefault(); setSearchQuery(searchDraft); setPage(1); setSelectedReportRow(null)}}>
            <input aria-label="Search report records" placeholder="Search report records…" value={searchDraft} onChange={event => setSearchDraft(event.target.value)} style={filterControl} />
            <button type="submit" style={exportBtn}><Icon name="search" size={15} />Search</button>
            {searchDraft && <button type="button" style={exportBtn} onClick={() => {setSearchDraft(''); setSearchQuery(''); setPage(1)}}>Clear</button>}
          </form>
          <button type="button" style={exportBtn} aria-pressed={mode === 'detail'} onClick={() => {setMode('detail');setPage(1);setSelectedReportRow(null)}}>Detailed</button>
          <button type="button" style={exportBtn} aria-pressed={mode === 'summary'} onClick={() => {setMode('summary');setPage(1);setSelectedReportRow(null)}}>Summary</button>
          {mode === 'summary' && groupOptions.length > 0 && <label>Group by <select aria-label="Summary grouping" value={groupValue} onChange={event => {setGroupIndex(Number(event.target.value));setPage(1)}} style={filterControl}>{groupOptions.map(option => <option key={option.index} value={option.index}>{option.label}</option>)}</select></label>}
        </div>
        <div className="report-filter-toolbar">
          <button type="button" className="report-filter-toggle" onClick={() => setFiltersOpen((value) => !value)} aria-expanded={filtersOpen}>
            <Icon name="filter_alt" size={16} /> Filters {activeFilterCount > 0 && <span>{activeFilterCount}</span>}
          </button>
          {supportsDates && reportId !== 'aging' && <div className="report-date-presets">
            <button type="button" onClick={() => applyDatePreset('today')}>Today</button>
            <button type="button" onClick={() => applyDatePreset('week')}>This week</button>
            <button type="button" onClick={() => applyDatePreset('month')}>This month</button>
          </div>}
          <span style={filterChip}><Icon name="visibility" size={14} />{scope}</span>
          <div className="report-filter-toolbar-spacer" />
          {prefKey && <><button type="button" style={exportBtn} onClick={saveCriteria}><Icon name="bookmark_add" size={15}/>Save criteria</button>{preferences.saved[reportId] && <><button type="button" style={exportBtn} onClick={loadCriteria}>Use saved criteria</button><button type="button" style={exportBtn} onClick={()=>editPreferences(old=>{const saved={...old.saved};delete saved[reportId];return {...old,saved}},'Saved criteria removed.')}>Forget saved criteria</button></>}</>}
          {activeFilterCount > 0 && <button type="button" className="report-clear-filters" onClick={clearFilters}><Icon name="filter_alt_off" size={15} />Clear filters</button>}
          {live && <button type="button" className="report-refresh-button" disabled={liveLoading} onClick={() => setRefreshKey((value) => value + 1)}><Icon name="sync" size={15} />{liveLoading ? 'Refreshing…' : 'Refresh'}</button>}
        </div>

        {filtersOpen && <div className="report-filter-grid">
          {supportsDates && <><FilterField label={reportId === 'aging' ? 'Expiry from' : 'From'}><input type="date" value={dateFrom} onChange={(event) => { setDateFrom(event.target.value); setPage(1) }} style={filterControl} /></FilterField><FilterField label={reportId === 'aging' ? 'Expiry through' : 'To'}><input type="date" value={dateTo} onChange={(event) => { setDateTo(event.target.value); setPage(1) }} style={filterControl} /></FilterField></>}
          {supportsStore && <FilterField label="Store"><select value={store} onChange={(event) => { setStore(event.target.value); setPage(1) }} style={filterControl}><option value="">All permitted stores</option>{app.data.locations.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></FilterField>}
          {supportsCategory && <FilterField label="Category"><select value={category} onChange={(event) => { setCategory(event.target.value); setPage(1) }} style={filterControl}><option value="">All categories</option>{app.data.categories.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></FilterField>}
          {supportsItem && <FilterField label="Article"><select value={item} onChange={(event) => { setItem(event.target.value); setPage(1) }} style={filterControl}><option value="">{reportId === 'movement' ? 'Choose Article…' : 'All Articles'}</option>{app.data.items.map((row) => <option key={row.id} value={row.id}>{row.name}{row.sku ? ` · ${row.sku}` : ''}</option>)}</select></FilterField>}
          {supportsDepartment && <FilterField label="Department"><select value={department} onChange={(event) => { setDepartment(event.target.value); setPage(1) }} style={filterControl}><option value="">All permitted departments</option>{app.data.departments.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></FilterField>}
          {supportsEmployee && <FilterField label="Employee"><select value={employee} onChange={(event) => { setEmployee(event.target.value); setPage(1) }} style={filterControl}><option value="">All permitted employees</option>{app.data.employees.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></FilterField>}
          {supportsSupplier && <FilterField label="Supplier"><select value={supplier} onChange={(event) => { setSupplier(event.target.value); setPage(1) }} style={filterControl}><option value="">All suppliers</option>{app.data.suppliers.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></FilterField>}
          {supportsDocumentFilters && <FilterField label="Document"><select value={documentType} onChange={(event) => { setDocumentType(event.target.value); setPage(1) }} style={filterControl}><option value="">All document types</option>{controlValues('document_type').map((value) => <option key={value} value={value}>{value}</option>)}</select></FilterField>}
          {supportsDocumentFilters && <FilterField label="Action"><select value={actionType} onChange={(event) => { setActionType(event.target.value); setPage(1) }} style={filterControl}><option value="">All actions</option>{controlValues('action').map((value) => <option key={value} value={value}>{value}</option>)}</select></FilterField>}
          {supportsStatus && <FilterField label="Status"><select value={reportStatus} onChange={(event) => { setReportStatus(event.target.value); setPage(1) }} style={filterControl}><option value="">All statuses</option>{(reportId === 'aging' ? Object.keys(expiryPalette) : controlValues('status')).map((value) => <option key={value} value={value}>{value}</option>)}</select></FilterField>}
          {supportsValueMinimum && <FilterField label="Minimum value"><input type="number" min="0" value={valueMin} onChange={(event) => { setValueMin(event.target.value); setPage(1) }} placeholder="0" style={filterControl} /></FilterField>}
        </div>}
      </section>

      {reportId === 'aging' && <div style={{display:'flex',flexWrap:'wrap',gap:8,padding:'10px 0'}}>{Object.entries(expiryPalette).map(([status,tone])=><span key={status} style={{...tone,borderRadius:5,padding:'5px 9px',fontSize:12,fontWeight:650}}>{status}{status==='Critical'?' · 1–7 days':status==='Expiring soon'?' · 8–30 days':status==='Valid'?' · 31+ days':''}</span>)}<small style={{alignSelf:'center'}}>Negative days = days overdue</small></div>}
      <section className="report-results-shell" aria-busy={liveLoading}>
        <div className="report-results-summary">
          <div><strong>Results</strong><span>{activeFilterCount ? `${report.rows.length} matching record${report.rows.length === 1 ? '' : 's'}` : `${report.rows.length} record${report.rows.length === 1 ? '' : 's'} in current scope`}</span></div>
          {liveError && <button type="button" onClick={() => setRefreshKey((value) => value + 1)}>Retry</button>}
        </div>
        <p className="report-table-browse-hint">Scroll across the table for more columns, or select a row to view its full details.</p>
        <div className="report-results-scroll" role="region" aria-label="Scrollable report results" tabIndex={0} style={{overflow:'auto',maxHeight:'65vh'}}>
          <div style={{ minWidth: 820 }}>
            <div className="report-table-header" style={{ position:'sticky',top:0,zIndex:2,display: 'grid', gridTemplateColumns: report.grid, borderBottom: '1px solid var(--border)', padding: '0 8px', background: 'var(--surface-2)' }}>
              {report.columns.map((col, i) => <div key={i} style={col.style}>{col.label}</div>)}
            </div>
            {liveLoading && <ReportState icon="sync" title="Loading report" detail="Retrieving the latest records for your working scope…" />}
            {!liveLoading && !visibleRows.length && <ReportState icon={liveError ? 'error' : needsItem ? 'inventory_2' : 'inbox'} title={liveError ? 'Report could not be loaded' : needsItem ? 'Choose an Article' : 'No matching records'} detail={emptyMessage} danger={Boolean(liveError)} />}
            {!liveLoading && visibleRows.map((row, ri) => (
              <button type="button" onClick={() => { if (mode === 'detail') setSelectedReportRow(row.data || Object.fromEntries(report.columns.map((column, index) => [column.label, row.cells[index]?.text || '—']))) }} key={ri} className="report-record-row hover-surface2" style={{ width: '100%', display: 'grid', gridTemplateColumns: report.grid, border: 0, borderBottom: '1px solid var(--border)', padding: '0 8px', background: 'var(--surface)', textAlign: 'left', cursor: 'pointer', font: 'inherit' }}>
                {row.cells.map((cell, ci) => <div key={ci} style={cell.style}>{cell.text}</div>)}
              </button>
            ))}
            {!liveLoading && !liveError && report.hasTotals && report.rows.length > 0 && <div className="report-totals-row" style={{ display: 'grid', gridTemplateColumns: report.grid, padding: '0 8px', background: 'var(--surface-2)' }}>{report.totals.map((cell, ci) => <div key={ci} style={cell.style}>{cell.text}</div>)}</div>}
          </div>
        </div>
        <footer className="report-pagination">
          <span>Showing {report.rows.length ? (page - 1) * pageSize + 1 : 0}–{Math.min(page * pageSize, report.rows.length)} of {report.rows.length}</span>
          <div><button disabled={page === 1} onClick={() => setPage((value) => Math.max(1, value - 1))} style={pager}>Previous</button><span>{page} / {pageCount}</span><button disabled={page === pageCount} onClick={() => setPage((value) => Math.min(pageCount, value + 1))} style={pager}>Next</button></div>
        </footer>
      </section>

      {selectedReportRow && <RecordDetailDrawer title={report.title} subtitle={String(selectedReportRow.reference || Object.values(selectedReportRow)[0] || 'Report row')} record={selectedReportRow} onClose={() => setSelectedReportRow(null)} actions={canOpenSource ? <button type="button" onClick={drillIntoSource} style={exportBtn}><Icon name="open_in_new" size={17} />{reportId === 'purchaseOrders' ? 'Open controlled LPO' : reportId === 'goodsReceipts' ? 'Open GRN' : 'Open source transaction'}</button> : undefined} />}
    </div>
  )
}

function ReportNotice({ icon, title, text }: { icon: string; title: string; text: string }) {
  return <div className="report-document-notice"><Icon name={icon} size={17} /><div><strong>{title}.</strong> {text}</div></div>
}

function FilterField({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="report-filter-field"><span>{label}</span>{children}</label>
}

function ReportState({ icon, title, detail, danger = false }: { icon: string; title: string; detail: string; danger?: boolean }) {
  return <div className={`report-result-state${danger ? ' is-danger' : ''}`}><span><Icon name={icon} size={20} /></span><strong>{title}</strong><p>{detail}</p></div>
}

function download(blob: Blob, filename: string) {
  const link = document.createElement('a')
  const url = URL.createObjectURL(blob)
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}

const filterControl: CSSProperties = { width: '100%', height: 36, border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: 'var(--text)', padding: '0 9px', font: 'inherit', fontSize: 11.5 }
const pager: CSSProperties = { height: 30, border: '1px solid var(--border)', borderRadius: 6, background: 'var(--surface)', color: 'var(--text-muted)', padding: '0 10px', cursor: 'pointer', font: 'inherit', fontSize: 11 }
