/** Pure validation/display helpers; procurement advice never authorises or posts transactions. */
export type ReportFilters={dateFrom:string;dateTo:string;threshold:string}
export type Metric=number|string|null|undefined
export type SupplierMetrics={
  branch_id?:string;branch_name?:string;supplier_id?:string;supplier_name?:string;currency?:string
  issued_orders?:Metric;ordered_lines?:Metric;due_lines?:Metric;on_time_lines?:Metric;late_or_overdue_lines?:Metric
  not_yet_due_lines?:Metric;no_due_date_lines?:Metric;delivery_on_time_pct?:Metric;posted_fill_pct?:Metric
  ordered_value?:Metric;physically_received_value?:Metric;posted_value?:Metric;open_value?:Metric;unposted_value?:Metric;rejected_value?:Metric
  missing_evidence_receipts?:Metric;missing_line_costs?:Metric
}
export type PriceChange={
  branch_id?:string;supplier_id?:string;item_id?:string;supplier_name?:string;item_name?:string;base_unit?:string;currency?:string
  previous_order_number?:string;previous_date?:string;previous_unit_price?:Metric;latest_order_number?:string;latest_date?:string
  latest_unit_price?:Metric;change_value?:Metric;change_pct?:Metric;flagged?:boolean
}
export type QuoteVariance={
  reference?:string;supplier_name?:string;item_name?:string;base_unit?:string;currency?:string
  quoted_unit_price?:Metric;baseline_unit_price?:Metric;change_pct?:Metric;baseline_order_number?:string;flagged?:boolean|null
  source_type?:string;evidence_status?:string;note?:string
}
export type SupplierReport={
  start_date:string;end_date:string;threshold_pct:Metric;
  summary:SupplierMetrics & {by_currency?:SupplierMetrics[];comparable_price_pairs?:Metric;price_changes?:Metric;no_prior_price_snapshot?:Metric}
  suppliers:SupplierMetrics[];price_changes:PriceChange[];quote_variances:QuoteVariance[];notes:string[]
}
export type Bottleneck={reference?:string;stage?:string;owner?:string;waiting_since?:string|null;waiting_days?:Metric;due_date?:string|null;past_due?:boolean|null;detail?:string}
export type SpendRow={label?:string;currency?:string;amount?:Metric;lines?:Metric}
export type WorkflowReport={start_date:string;end_date:string;as_of:string;bottlenecks:Bottleneck[];spend:{
  by_department:SpendRow[];by_supplier:SpendRow[];by_period:SpendRow[];by_currency:SpendRow[];missing_line_costs?:Metric
  missing_currency_lines?:Metric;unknown_department_lines?:Metric;excluded_unconfirmed_lines?:Metric
};notes:string[]}

const notRecorded='Not recorded'
function dateNumber(value:string):number|null {
  if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return null
  const ms=Date.parse(value+'T00:00:00Z')
  return Number.isFinite(ms)&&new Date(ms).toISOString().slice(0,10)===value?ms:null
}
export function defaultIntelligenceFilters(today:string):ReportFilters {
  const end=dateNumber(today)
  if(end===null)throw new Error('Invalid reporting date')
  return {dateFrom:new Date(end-29*86400000).toISOString().slice(0,10),dateTo:today,threshold:'10'}
}
export function validateIntelligenceFilters(filters:ReportFilters,today:string):string|null {
  const from=dateNumber(filters.dateFrom),to=dateNumber(filters.dateTo),now=dateNumber(today)
  if(from===null||to===null||now===null)return 'Enter a valid start and end date.'
  if(from>to||to>now||to-from>365*86400000)return 'Choose an ordered date range of up to 366 days, ending no later than today.'
  if(!/^\d+(?:\.\d{1,2})?$/.test(filters.threshold.trim())||Number(filters.threshold)<0||Number(filters.threshold)>100)return 'Enter an advisory percentage from 0 to 100, using up to two decimal places.'
  return null
}
export function recordedMetric(value:Metric):number|null {
  if((typeof value!=='string'&&typeof value!=='number')||String(value).trim()==='')return null
  const converted=Number(value)
  return Number.isFinite(converted)?converted:null
}
export function metricText(value:Metric,suffix=''):string {
  const n=recordedMetric(value)
  return n===null?notRecorded:new Intl.NumberFormat('en-UG',{maximumFractionDigits:2}).format(n)+suffix
}
/** Keep the API's exact decimal digits (including frozen 4-place unit prices). */
export function currencyText(value:Metric,currency?:string):string {
  if(value===null||value===undefined||typeof currency!=='string'||!currency.trim()||currency.toUpperCase()==='UNSPECIFIED')return notRecorded
  const decimal=String(value).trim().match(/^(-?)(\d+)(?:\.(\d+))?$/)
  if(!decimal)return notRecorded
  const [,sign,whole,fraction]=decimal
  return currency.trim().toUpperCase()+' '+sign+whole.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(fraction?'.'+fraction:'')
}
export function priceReview(row:{change_pct?:Metric;flagged?:boolean|null},threshold:Metric):{label:string;tone:'warn'|'neutral'|'good'} {
  const change=recordedMetric(row.change_pct),limit=recordedMetric(threshold)
  if(change===null||limit===null)return {label:'No comparable evidence',tone:'neutral'}
  // Never treat zero or a price reduction as a price increase, even if the threshold is 0.
  return change>0&&(typeof row.flagged==='boolean'?row.flagged:change>=limit)?{label:'Review increase',tone:'warn'}:
    change<0?{label:'Price fell',tone:'good'}:{label:change===0?'No increase':'Below threshold',tone:'neutral'}
}
export function reportQuery(filters:ReportFilters,withThreshold=false):string {
  const query=new URLSearchParams({date_from:filters.dateFrom,date_to:filters.dateTo})
  if(withThreshold)query.set('threshold_pct',filters.threshold.trim())
  return query.toString()
}
const object=(value:unknown):value is Record<string,unknown>=>Boolean(value)&&typeof value==='object'&&!Array.isArray(value)
const objectRows=(value:unknown):boolean=>Array.isArray(value)&&value.every(object)
const validNotes=(value:unknown):boolean=>Array.isArray(value)&&value.every(note=>typeof note==='string')
const validRange=(value:Record<string,unknown>,filter:ReportFilters)=>value.start_date===filter.dateFrom&&value.end_date===filter.dateTo
export function supplierPayload(value:unknown,filter:ReportFilters):SupplierReport {
  if(!object(value)||!validRange(value,filter)||!object(value.summary)||!objectRows(value.suppliers)||!objectRows(value.price_changes)||!objectRows(value.quote_variances)||!validNotes(value.notes)
    ||recordedMetric(value.threshold_pct as Metric)!==Number(filter.threshold)){
    throw new Error('Supplier report could not be confirmed for these filters. Please retry.')
  }
  return value as unknown as SupplierReport
}
export function workflowPayload(value:unknown,filter:ReportFilters):WorkflowReport {
  if(!object(value)||!validRange(value,filter)||typeof value.as_of!=='string'||!objectRows(value.bottlenecks)||!object(value.spend)||!validNotes(value.notes)
    ||!['by_department','by_supplier','by_period','by_currency'].every(field=>objectRows((value.spend as Record<string,unknown>)[field]))){
    throw new Error('Workflow and spending report could not be confirmed for these filters. Please retry.')
  }
  return value as unknown as WorkflowReport
}
