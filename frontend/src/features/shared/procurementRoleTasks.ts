/** Read-only procurement guidance derived from existing authorized work queues.
 * No role or transaction authority is granted here. Unknown dates never imply lateness.
 */
export type TaskRow = Record<string, unknown>
export type TaskSource = 'requests'|'issues'|'grns'|'dispatch'|'requisitions'|'orders'|'approvals'|'invoices'|'payments'|'stockCounts'|'departmentReturns'
export type TaskData = Partial<Record<TaskSource, TaskRow[]>>
export type RoleTask = { id:string; reference:string; detail:string; since:string; deadline:string; deadlineLabel:string; overdue:boolean }
export type RoleTaskGroup = { key:string; title:string; action:string; route:string; source:TaskSource; rows:RoleTask[]; available:boolean }
export type RoleTaskPlan = { sources:TaskSource[]; fallback:{title:string;action:string;route:string}; scope:string }
const str=(value:unknown)=>String(value??'').trim()
const roleKey=(value:unknown)=>str(value).toLowerCase().replace(/_/g,' ')
const state=(row:TaskRow)=>str(row.status).toLowerCase()
const has=(row:TaskRow,...values:string[])=>values.includes(state(row))
const supervisors=['department supervisor','outlet supervisor','supervisor']
const buyers=['procurement manager','procurement officer']
export const procurementPlan=(roleInput:string):RoleTaskPlan|null=>{
 const role=roleKey(roleInput)
 const fallback=(title:string,action:string,route:string)=>({title,action,route})
 const scope='Current authorised records'
 if(supervisors.includes(role))return {sources:['requests','issues'],fallback:fallback('Request supplies as needed','New internal requisition','new-store-request'),scope}
 if(role==='department head')return {sources:['requests'],fallback:fallback('Review or create a department request','Department requisitions','workflow-stores'),scope}
 if(role==='store keeper')return {sources:['requests','dispatch','grns','departmentReturns'],fallback:fallback('Check your assigned stores','Stock on hand','stock-on-hand'),scope}
 if(role==='cost controller')return {sources:['requests','stockCounts'],fallback:fallback('Review stock availability and costing','Stock on hand','stock-on-hand'),scope}
 if(buyers.includes(role))return {sources:role==='procurement manager'?['approvals','requisitions','orders']:['requisitions','orders'],fallback:fallback('Review open purchasing records','Procurement workbench','workflow-procure'),scope}
 if(role==='financial manager'||role==='general manager')return {sources:role==='financial manager'?['approvals','payments','stockCounts']:['approvals','payments'],fallback:fallback('Review purchasing records','LPO approvals','workflow-procure'),scope:'Authorised property-wide approvals'}
 if(role==='receiving clerk')return {sources:['orders'],fallback:fallback('Open the receiving register','Receiving & GRN','workflow-procure'),scope}
 if(role==='accounts payable clerk')return {sources:['invoices','payments'],fallback:fallback('Review supplier invoices','Invoices & matching','workflow-pay'),scope}
 return null
}
const dateOnly=(value:unknown)=>{
 const raw=str(value)
 const match=/^\d{4}-\d{2}-\d{2}$/.exec(raw)
 if(!match)return ''
 const date=new Date(raw+'T00:00:00Z')
 return Number.isFinite(date.getTime())&&date.toISOString().slice(0,10)===raw?raw:''
}
const timestamp=(value:unknown)=>{
 const raw=str(value)
 if(!raw||!Number.isFinite(Date.parse(raw)))return ''
 return raw
}
/** Backend does not configure an approval SLA. A requested/delivery/payment date
 * is a deadline for that business event, not a fabricated approval deadline. */
function task(row:TaskRow, today:string, detail:string, since:unknown, deadline:unknown='', deadlineLabel='', reference?:unknown):RoleTask{
 const expiry=dateOnly(deadline)
 return {id:str(row.id),reference:str(reference||row.requisition_no||row.requisition_number||row.lpo_number||row.po_number||row.grn_number||row.issue_no||row.invoice_number||row.count_no||row.return_no||row.reference)||'Record',detail,since:timestamp(since),deadline:expiry,deadlineLabel,overdue:!!expiry&&!!dateOnly(today)&&expiry<today}
}
function stageSince(row:TaskRow) {
 const steps=Array.isArray(row.approval_steps)?(row.approval_steps as TaskRow[]).slice().sort((a,b)=>Number(a.stage)-Number(b.stage)):[]
 const index=steps.findIndex(step=>state(step)==='pending')
 const decisions=index>0?steps.slice(0,index).reverse():[]
 return decisions.find(step=>['approved','skipped'].includes(state(step))&&timestamp(step.decided_at))?.decided_at||row.submitted_for_approval_at
}
export function buildRoleTasks(roleInput:string,data:TaskData,today:string,actorId:string,employeeId:string=''):RoleTaskGroup[]{
 const role=roleKey(roleInput), groups:RoleTaskGroup[]=[]
 const add=(source:TaskSource,key:string,title:string,action:string,route:string,match:(r:TaskRow)=>boolean,convert:(r:TaskRow)=>RoleTask)=>{
  const rows=data[source]
  groups.push({key,title,action,route,source,available:Array.isArray(rows),rows:(rows||[]).filter(match).map(convert).filter(row=>!!row.id).sort((a,b)=>Number(b.overdue)-Number(a.overdue)||(Date.parse(a.since)||Infinity)-(Date.parse(b.since)||Infinity))})
 }
 const request=(row:TaskRow,detail:string,since:unknown)=>task(row,today,detail,since,row.required_date,'Requested need date')
 const order=(row:TaskRow,detail:string,since:unknown,deadline:unknown='')=>task(row,today,detail,since,deadline,'Delivery target')
 if(supervisors.includes(role)){
  add('issues','pickup','Transfers ready for pickup','Confirm pickup','incoming-pickup',r=>str(r.fulfillment_status)==='in_transit'&&!r.signed_at,r=>task(r,today,'Verify the physical handover and sign',r.dispatched_at))
  add('requests','drafts','Requests to finish','Continue requisitions','workflow-stores',r=>has(r,'draft','rejected'),r=>request(r,has(r,'rejected')?'Correct or review rejected request':'Add articles and submit',r.created_at))
 } else if(role==='department head'){
  add('requests','hod','Department approvals','Review department approvals','workflow-stores',r=>has(r,'pending_department_approval'),r=>request(r,'Check quantities and decide',r.created_at))
 } else if(role==='cost controller'){
  add('requests','control','Cost Control reviews','Review request quantities','workflow-stores',r=>has(r,'submitted')&&!!r.department_approved_at,r=>request(r,'Verify stock availability and approved quantities',r.department_approved_at))
  add('stockCounts','bookCount','Approved stock counts to book','Review approved counts','store-inventory',r=>has(r,'approved')&&r.inventory_changes_applied===false,r=>task(r,today,'Review count evidence and reconciliation before booking; no automatic adjustment',null))
  add('stockCounts','countDraft','Physical counts to finish','Continue stock counts','store-inventory',r=>has(r,'draft','in_progress')&&r.inventory_changes_applied===false,r=>task(r,today,'Record and save the actual physical quantities before submitting',r.created_at))
 } else if(role==='store keeper'){
  add('grns','unposted','Received GRNs awaiting posting','Review unposted GRNs','grn-posting',r=>!has(r,'posted','cancelled'),r=>task(r,today,'Verify and post only if the receipt is still unposted',r.received_date||r.created_at))
  add('requests','stores','Requests to review','Review store requests','workflow-stores',r=>has(r,'submitted')&&!!r.department_approved_at,r=>request(r,'Check stock and forward shortages if required',r.department_approved_at))
  add('dispatch','dispatch','Transfers ready to fulfill','Open transfer fulfillment','transfer-dispatch',()=>true,r=>request(r,'Review outstanding approved goods and dispatch what is available',r.approved_at||r.created_at))
  add('departmentReturns','returnDraft','Department returns awaiting completion','Open department returns','department-returns-new',r=>r.inventory_changes_applied===false,r=>task(r,today,'Verify the physical goods and signed issue evidence before posting',r.created_at))
 } else if(buyers.includes(role)){
  if(role==='procurement manager')add('approvals','lpoApproval','Assigned LPO approvals','Open procurement queues','workflow-procure',r=>has(r,'pending_approval'),r=>order(r,'Review the assigned purchasing approval',stageSince(r),r.expected_date))
  add('requisitions','buy','Approved purchase requests','Open procurement queues','workflow-procure',r=>has(r,'approved','partially_ordered'),r=>task(r,today,'Review sourcing and remaining quantities',r.approved_at||r.created_at,r.expected_date,'Delivery target'))
  add('orders','draftLpo','Draft LPOs to review','Open procurement queues','workflow-procure',r=>has(r,'draft'),r=>order(r,'Confirm LPO details and submit for approval',r.created_at))
  add('orders','issueLpo','Approved LPOs to release','Open procurement queues','workflow-procure',r=>has(r,'approved'),r=>order(r,'Print the authorised LPO and release to receiving',r.approved_at,r.expected_date))
 } else if(role==='financial manager'||role==='general manager'){
  add('approvals','lpoApproval','Assigned LPO approvals','Open LPO approvals','workflow-procure',r=>has(r,'pending_approval'),r=>order(r,'Review the assigned approval stage',stageSince(r),r.expected_date))
  if(role==='financial manager')add('payments','paymentApproval','Supplier payments to authorise','Open finance workspace','workflow-pay',r=>has(r,'submitted')&&!!actorId&&!!r.created_by&&str(r.created_by)!==actorId,r=>task(r,today,'Independent Finance authorisation',r.submitted_at))
  add('payments','paymentRelease','Supplier payment instructions to release','Open finance workspace','workflow-pay',r=>has(r,'approved')&&!!actorId&&!!r.created_by&&!!r.approved_by&&str(r.created_by)!==actorId&&str(r.approved_by)!==actorId,r=>task(r,today,'Release for bank execution; not settlement',r.approved_at))
  if(role==='financial manager')add('stockCounts','countApproval','Stock counts awaiting independent review','Review stocktake variances','stocktake-variance',r=>has(r,'submitted')&&r.inventory_changes_applied===false&&!!employeeId&&!!r.conducted_by&&str(r.conducted_by)!==employeeId,r=>task(r,today,'Review the submitted count and variance evidence independently',null))
 } else if(role==='receiving clerk'){
  add('orders','receive','Deliveries awaiting receipt','Open receiving register','workflow-procure',r=>has(r,'issued','partially_received'),r=>order(r,'Receive and inspect only when goods physically arrive',r.sent_at,r.expected_date||r.delivery_due_date))
 } else if(role==='accounts payable clerk'){
  add('invoices','match','Invoices requiring matching','Match supplier invoices','workflow-pay',r=>has(r,'draft','exception'),r=>task(r,today,has(r,'exception')?'Resolve matching differences':'Compare LPO, accepted GRN and invoice',r.created_at,r.due_date,'Invoice payment due date'))
  add('invoices','invoiceApproval','Matched invoices for independent review','Review matched invoices','workflow-pay',r=>has(r,'matched')&&!!actorId&&!!r.created_by&&str(r.created_by)!==actorId,r=>task(r,today,'Independent invoice approval',r.updated_at,r.due_date,'Invoice payment due date'))
  add('payments','paymentDraft','Own draft payment instructions','Submit payment instructions','workflow-pay',r=>has(r,'draft')&&!!actorId&&str(r.created_by)===actorId,r=>task(r,today,'Check amount and submit for independent authorisation',r.created_at))
 }
 return groups
}
export function priorityTaskGroup(groups:RoleTaskGroup[]):RoleTaskGroup|undefined{
 return groups.find(group=>group.rows.some(row=>row.overdue))||groups.find(group=>group.rows.length>0)
}
