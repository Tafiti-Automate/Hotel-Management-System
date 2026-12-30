export type AuditRegister<T>={count:number;shown:number;rows:T[]}
export type RevenueCentre={id:string;name:string;gross:string;net:string;tax:string;refunds:string}
export type DepartmentRevenue={code:string;name:string;net:string}
export type FolioException={id:string;reference:string;charges:string;settlements:string;balance:string;unapplied_advance:string}
export type StayException={id:string;reference:string;kind:string;arrival:string;departure:string;reason:string}
export type PendingJournal={id:string;reference:string;date:string;status:string}
export type CashierShift={id:string;outlet:string;cashier:string;opened_at:string;closed_at:string|null;opening_float:string;cash_sales:string;refunds:string;advances:string;expected:string;counted:string|null;variance:string|null;status:string;note:string}
export type AdvancedAudit={schema:1;revenue_centres:AuditRegister<RevenueCentre>;department_revenue:AuditRegister<DepartmentRevenue>;unallocated_revenue:string;outstanding_folios:AuditRegister<FolioException>;stay_exceptions:AuditRegister<StayException>;pending_journals:AuditRegister<PendingJournal>;cashier_shifts:AuditRegister<CashierShift>;shortage:string;overage:string;no_show_candidates:number;overstay_candidates:number;digest:string}
export type Outlet={id:string;outlet:string;status:string;cash:string;variance:string}
export type NightAuditReport={business_date:string;next_audit_date:string;status:string;can_submit:boolean;fingerprint:string;blockers:string[];accommodation_gross:string;accommodation_net:string;pos_net:string;pos_cash_sales:string;pos_electronic_sales?:string;pos_account_sales:string;pos_refunds:string;room_charge_subset:string;output_tax:string;deposits_received:string;deposit_applications:string;bank_folio_receipts:string;guest_receivables_at_cutoff:string;guest_advances_at_cutoff:string;gl_debit:string;gl_credit:string;gl_revenue:string;posted_journals:number;arrivals:number;departures:number;inhouse_count:number;occupancy:{reservation:string;current_room:string}[];outlets:Outlet[];notice:string;advanced?:AdvancedAudit}
export type NightAuditRecord={id:string;date:string;status:string;prepared_by:string;closed_by:string;evidence:string;review_note:string;snapshot:NightAuditReport}
export type DateControl={local_date:string;next_audit_date:string;last_closed_date:string|null;completed_dates_due:number;status:'due'|'waiting'|'submitted';transaction_dating:'local_calendar'}
export type NightAuditData={report:NightAuditReport;history:NightAuditRecord[];date_control?:DateControl}
export const auditMoney=(value:string|null|undefined)=>value==null||value===''||!Number.isFinite(Number(value))?'—':Number(value).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
export const auditLabel=(value:string)=>value.replaceAll('_',' ').replace(/^./,s=>s.toUpperCase())
export const financialRows=(report:NightAuditReport):[string,string|undefined][]=>[
 ['Accommodation gross',report.accommodation_gross],['Accommodation net',report.accommodation_net],['POS net revenue',report.pos_net],
 ['Cash sales',report.pos_cash_sales],['Electronic sales',report.pos_electronic_sales],['Account sales',report.pos_account_sales],['POS refunds',report.pos_refunds],
 ['Room charges (included in POS sales)',report.room_charge_subset],['Native output tax',report.output_tax],['Advances received',report.deposits_received],
 ['Deposit applications (not revenue)',report.deposit_applications],['Verified folio bank receipts',report.bank_folio_receipts],
 ['Guest receivables at cutoff',report.guest_receivables_at_cutoff],['Guest advances at cutoff',report.guest_advances_at_cutoff],
 ['Internal GL revenue, all sources',report.gl_revenue],['GL debits',report.gl_debit],['GL credits',report.gl_credit],
]
function csvCell(value:unknown){
 let text=value==null?'':String(value)
 // Prevent Excel-style formula interpretation of externally supplied notes
 // and identifiers while preserving literal signed decimal amounts.
 if(/^[\s\uFEFF]*[=+\-@]/.test(text)&&!/^[-+]?\d+(?:\.\d+)?$/.test(text))text="'"+text
 return '"'+text.replaceAll('"','""')+'"'
}
export function managementCsv(report:NightAuditReport,record?:NightAuditRecord){
 const rows:unknown[][]=[['Section','Reference','Measure','Value','Note'],['Audit',report.business_date,'Status',record?.status||report.status,'Internal native-source reconciliation; not a fiscal invoice'],['Audit',report.business_date,'Fingerprint',report.fingerprint,''],
 ['Audit',report.business_date,'Prepared by',record?.prepared_by,''],['Audit',report.business_date,'Reviewed by',record?.closed_by,''],['Audit',report.business_date,'Evidence',record?.evidence,''],['Audit',report.business_date,'Review note',record?.review_note,''],
 ['Occupancy',report.business_date,'Arrivals',report.arrivals,''],['Occupancy',report.business_date,'Departures',report.departures,''],['Occupancy',report.business_date,'In-house at cutoff',report.inhouse_count,'']]
 financialRows(report).forEach(([label,value])=>rows.push(['Financial totals',report.business_date,label,value,'UGX']))
 report.blockers.forEach(b=>rows.push(['Clearance',report.business_date,'Blocking exception','',b]))
 report.outlets.forEach(r=>rows.push(['Outlet closure',r.outlet,'Status',r.status,''],['Outlet closure',r.outlet,'Cash sales',r.status==='closed'?r.cash:null,'UGX'],['Outlet closure',r.outlet,'Variance',r.status==='closed'?r.variance:null,'UGX']))
 const a=report.advanced
 if(a){
  function register<T>(name:string,data:AuditRegister<T>,render:(row:T)=>unknown[][]){rows.push([name,'','Register total',data.count,'Showing '+data.shown+' of '+data.count]);data.rows.forEach(r=>rows.push(...render(r)))}
  register('Native revenue centres',a.revenue_centres,r=>[['Native revenue centres',r.name,'Gross',r.gross,'UGX'],['Native revenue centres',r.name,'Net',r.net,'UGX'],['Native revenue centres',r.name,'Tax',r.tax,'UGX'],['Native revenue centres',r.name,'Refunds',r.refunds,'UGX']])
  register('GL department revenue',a.department_revenue,r=>[['GL department revenue',r.code,'Net revenue',r.net,r.name]])
  register('Outstanding guest folios',a.outstanding_folios,r=>[['Outstanding guest folios',r.reference,'Posted charges',r.charges,'UGX'],['Outstanding guest folios',r.reference,'Settlements',r.settlements,'UGX'],['Outstanding guest folios',r.reference,'Posted balance',r.balance,'UGX'],['Outstanding guest folios',r.reference,'Unapplied advance',r.unapplied_advance,'UGX']])
  register('Stay exceptions',a.stay_exceptions,r=>[['Stay exceptions',r.reference,auditLabel(r.kind),r.arrival+' to '+r.departure,r.reason]])
  register('Unposted journals',a.pending_journals,r=>[['Unposted journals',r.reference,'Status',r.status,r.date]])
  register('Cashier shifts',a.cashier_shifts,r=>[['Cashier shifts',r.id,'Cashier',r.cashier,r.outlet],['Cashier shifts',r.id,'Opening float',r.opening_float,'UGX'],['Cashier shifts',r.id,'Cash sales',r.cash_sales,'UGX'],['Cashier shifts',r.id,'Refunds',r.refunds,'UGX'],['Cashier shifts',r.id,'Advances',r.advances,'UGX'],['Cashier shifts',r.id,'Expected cash',r.expected,'UGX'],['Cashier shifts',r.id,'Physical count',r.counted,'UGX'],['Cashier shifts',r.id,'Variance',r.variance,'UGX'],['Cashier shifts',r.id,'Review state',r.status,r.note]])
  rows.push(['Cash variances','','Shortages',a.shortage,'UGX (separate, not netted)'],['Cash variances','','Overages',a.overage,'UGX (separate, not netted)'])
 }else rows.push(['Audit','','Detail registers','','Legacy audit snapshot; advanced detail was not recorded'])
 return '\uFEFF'+rows.map(row=>row.map(csvCell).join(',')).join('\r\n')+'\r\n'
}
