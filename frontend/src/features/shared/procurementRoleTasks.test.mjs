import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {buildRoleTasks,priorityTaskGroup,procurementPlan} from './procurementRoleTasks.ts'
const today='2026-12-25', actor='user-A'
const groups=(role,data)=>buildRoleTasks(role,data,today,actor)
test('assigned LPO approvals only use approval inbox; actual past target never inferred from age',()=>{
 const own={id:'A',lpo_number:'LPO-A',status:'pending_approval',submitted_for_approval_at:'2026-12-01T10:00:00Z',approval_steps:[{stage:1,status:'approved',decided_at:'2026-12-22T09:00:00Z'},{stage:2,status:'pending'}]}
 const future={id:'X',lpo_number:'LPO-X',status:'pending_approval'}
 const view=groups('Financial Manager',{approvals:[own],orders:[future],payments:[]})
 assert.equal(view[0].rows.length,1)
 assert.equal(view[0].rows[0].reference,'LPO-A')
 assert.equal(view[0].rows[0].since,'2026-12-22T09:00:00Z')
 assert.equal(view[0].rows[0].overdue,false)
 assert.equal(view[0].available,true)
 const partial=groups('Financial Manager',{payments:[]})
 assert.equal(partial[0].available,false)
 assert.equal(priorityTaskGroup(partial),undefined)
})
test('department approvals order true overdue requests first, with due-today and invalid dates not overdue',()=>{
 const view=groups('Department Head',{requests:[
  {id:'done',status:'approved',required_date:'2026-01-01'},
  {id:'today',status:'pending_department_approval',required_date:today,created_at:'2026-12-20'},
  {id:'invalid',status:'pending_department_approval',required_date:'2026-02-31'},
  {id:'late',status:'pending_department_approval',required_date:'2026-12-24',created_at:'2026-12-24'},
 ]})
 assert.deepEqual(view[0].rows.map(row=>row.id),['late','today','invalid'])
 assert.deepEqual(view[0].rows.map(row=>row.overdue),[true,false,false])
 assert.equal(view[0].rows[0].deadlineLabel,'Requested need date')
})
test('procurement task priority follows assigned approvals, approved demand, drafts and release, not historical records',()=>{
 const view=groups('Procurement Manager',{approvals:[],requisitions:[{id:'PR',requisition_number:'PR-1',status:'approved'},{id:'ordered',status:'ordered'},{id:'fulfilled',status:'fulfilled'}],orders:[{id:'draft',status:'draft'},{id:'received',status:'received'},{id:'released',status:'issued'},{id:'approved',status:'approved'}]})
 assert.equal(priorityTaskGroup(view)?.key,'buy')
 assert.equal(view.find(g=>g.key==='buy').rows[0].reference,'PR-1')
 assert.equal(view.find(g=>g.key==='draftLpo').rows.length,1)
 assert.equal(view.find(g=>g.key==='issueLpo').rows.length,1)
 assert.equal(procurementPlan('Procurement Officer').sources.includes('approvals'),false)
})
test('store and receiving queues exclude posted/closed records and flag only actual expected delivery dates',()=>{
 const stores=groups('Store Keeper',{grns:[{id:'posted',status:'posted'},{id:'pending',status:'inspected'}],requests:[],dispatch:[{id:'dispatch',reference:'REQ-1'}]})
 assert.equal(stores[0].rows.length,1)
 assert.equal(stores[2].rows[0].reference,'REQ-1')
 const reception=groups('Receiving Clerk',{orders:[{id:'received',status:'received'},{id:'partial',status:'partially_received',expected_date:'2026-12-23'},{id:'open',status:'issued'}]})
 assert.equal(reception[0].rows.length,2)
 assert.equal(reception[0].rows[0].id,'partial')
 assert.equal(reception[0].rows[0].overdue,true)
})
test('payment queues preserve maker/checker and release is not settlement',()=>{
 const invoices=[{id:'match',status:'draft',due_date:'2026-12-24'},{id:'own',status:'matched',created_by:actor},{id:'other',status:'matched',created_by:'other-user'}]
 const payments=[{id:'own-draft',status:'draft',created_by:actor},{id:'other-draft',status:'draft',created_by:'other-user'},{id:'blocked-submit',status:'submitted',created_by:actor},{id:'submit',status:'submitted',created_by:'other-user'},{id:'blocked-release',status:'approved',created_by:'other-user',approved_by:actor},{id:'release',status:'approved',created_by:'other-user',approved_by:'third-user'},{id:'released',status:'released',created_by:'other-user',approved_by:'third-user'}]
 const ap=groups('Accounts Payable Clerk',{invoices,payments})
 assert.deepEqual(ap.map(g=>g.rows.map(r=>r.id)),[['match'],['other'],['own-draft']])
 const fm=groups('Financial Manager',{approvals:[],payments})
 assert.deepEqual(fm.slice(1,3).map(g=>g.rows.map(r=>r.id)),[['submit'],['release']])
 assert.match(fm[2].rows[0].detail,/not settlement/)
 assert.equal(fm.find(g=>g.key==='countApproval').available,false)
 assert.equal(procurementPlan('System Administrator'),null)
})
test('dashboard, supermarket home, and Accounts Payable landing use the same guarded read-only priority panel',()=>{
 const read=(path)=>readFileSync(new URL(path,import.meta.url),'utf8')
 assert.match(read('../../screens/DashboardV2.tsx'),/<ProcurementNextActions\s*\/>/)
 assert.match(read('../../screens/RetailPerformance.tsx'),/<ProcurementNextActions\s*\/>/)
 assert.match(read('../../screens/FinanceWorkbench.tsx'),/isAccountsPayable&&<ProcurementNextActions/)
 const panel=read('../../components/ProcurementNextActions.tsx')
 assert.match(panel,/captureSessionGuard\(\)/)
 assert.match(panel,/result.scope!==scope/)
 assert.match(panel,/canAccessRoute\(app.user,group.route\)/)
 assert.doesNotMatch(panel,/runBackendAction|createBackendRecord|updateBackendRecord/)
 assert.match(panel,/Some queues are unavailable or restricted/)
 assert.match(panel,/data-testid="procurement-next-action"/)
})

test('stock counts and returns surface only actual pending records and preserve independent count approval',()=>{
 const stockCounts=[{id:'draft',count_no:'SC-DRAFT',status:'in_progress',inventory_changes_applied:false,created_at:'2026-12-22'}, {id:'approved',count_no:'SC-APPROVED',status:'approved',inventory_changes_applied:false,count_date:'2026-12-01'}, {id:'submitted-own',count_no:'SC-OWN',status:'submitted',conducted_by:'employee-A',inventory_changes_applied:false},{id:'submitted-other',count_no:'SC-OTHER',status:'submitted',conducted_by:'employee-B',inventory_changes_applied:false},{id:'posted',status:'applied',inventory_changes_applied:true},{id:'unknown',status:'approved'}]
 const cc=groups('Cost Controller',{requests:[],stockCounts})
 assert.deepEqual(cc.find(g=>g.key==='bookCount').rows.map(r=>r.reference),['SC-APPROVED'])
 assert.deepEqual(cc.find(g=>g.key==='countDraft').rows.map(r=>r.reference),['SC-DRAFT'])
 assert.equal(cc.find(g=>g.key==='bookCount').rows[0].overdue,false)
 assert.equal(cc.find(g=>g.key==='bookCount').rows[0].since,'')
 const fm=buildRoleTasks('Financial Manager',{approvals:[],payments:[],stockCounts},today,actor,'employee-A')
 assert.deepEqual(fm.find(g=>g.key==='countApproval').rows.map(r=>r.reference),['SC-OTHER'])
 const stores=groups('Store Keeper',{requests:[],dispatch:[],grns:[],stockCounts,departmentReturns:[{id:'R1',return_no:'RETURN-1',inventory_changes_applied:false},{id:'R2',inventory_changes_applied:true},{id:'R3'}]})
 assert.equal(stores.some(g=>g.source==='stockCounts'),false)
 assert.deepEqual(stores.find(g=>g.key==='returnDraft').rows.map(r=>r.reference),['RETURN-1'])
 assert.equal(procurementPlan('Store Keeper').sources.includes('stockCounts'),false)
 assert.equal(procurementPlan('Procurement Manager').sources.includes('stockCounts'),false)
})
