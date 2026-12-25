import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { procurementProgress } from './procurementProgress.ts'
const states = (kind, row, related=[]) => procurementProgress(kind, row, related).steps.map(step => step.state)
test('request progress uses persisted lifecycle rather than selected screen', () => {
  assert.deepEqual(procurementProgress('requisition', {status:'draft'}).steps.map(s=>s.label), ['Request','Approval','Purchase','Delivery','Completed'])
  assert.deepEqual(states('requisition', {status:'submitted'}), ['done','current','waiting','waiting','waiting'])
  assert.deepEqual(states('requisition', {status:'approved'}), ['done','done','current','waiting','waiting'])
  assert.deepEqual(states('requisition', {status:'partially_ordered'}), ['done','done','current','waiting','waiting'])
  assert.match(procurementProgress('requisition',{status:'partially_ordered'}).message,/outstanding/)
  assert.deepEqual(states('requisition', {status:'partially_received'}), ['done','done','done','current','waiting'])
  assert.match(procurementProgress('requisition',{status:'partially_received'}).message,/not yet fully fulfilled/)
  assert.deepEqual(states('requisition', {status:'fulfilled'}), ['done','done','done','done','done'])
  assert.deepEqual(states('requisition', {status:'closed'}), ['done','done','done','done','done'])
  for (const status of ['cancelled','rejected','nonexistent']) {
    assert.ok(states('requisition',{status}).includes('stopped'))
    assert.equal(states('requisition',{status})[4], 'waiting')
  }
})
test('partial or received LPO cannot falsely signal completed before all linked requisitions are fulfilled', () => {
  assert.deepEqual(states('order',{status:'pending_approval'}),['done','done','current','waiting','waiting'])
  assert.match(procurementProgress('order',{status:'pending_approval', approval_steps:[{status:'pending', stage_name:'Financial Manager'}]}).message,/Financial Manager/)
  assert.deepEqual(states('order',{status:'partially_received'}),['done','done','done','current','waiting'])
  const full = {status:'received', requisition:'r1',source_requisitions:['r2']}
  assert.equal(states('order',full)[4],'waiting')
  assert.equal(states('order',full,[{id:'r1',status:'fulfilled'}])[4],'waiting')
  assert.equal(states('order',full,[{id:'r1',status:'fulfilled'},{id:'r2',status:'partially_received'}])[4],'waiting')
  assert.equal(states('order',full,[{id:'r1',status:'fulfilled'},{id:'r2',status:'closed'}])[4],'done')
  for (const status of ['rejected','cancelled']) assert.equal(states('order',{status})[4],'waiting')
})
test('internal stock requests distinguish issue from supplier purchase and never mark partial issue completed', () => {
  assert.equal(states('store',{status:'pending_department_approval'})[1],'current')
  assert.equal(states('store',{status:'awaiting_procurement',procurement_requisition:'r1'})[2],'current')
  assert.equal(states('store',{status:'partially_issued',procurement_requisition:'r1'})[4],'waiting')
  assert.deepEqual(states('store',{status:'issued'}),['done','done','skipped','current','waiting'])
  assert.match(procurementProgress('store',{status:'issued'}).message,/signed pickup or acknowledgement/)
  assert.deepEqual(states('store',{status:'issued',procurement_requisition:'r1'}),['done','done','done','current','waiting'])
  assert.deepEqual(states('store',{status:'completed'}),['done','done','skipped','done','done'])
  assert.match(procurementProgress('store',{status:'submitted'}).message,/Cost Control or Stores/)
  assert.deepEqual(states('store',{status:'completed',procurement_requisition:'r1'}),['done','done','done','done','done'])
})
test('actual procurement and department record panels render progress and direct LPO handoff', () => {
  const workbench = readFileSync(new URL('../../screens/ProcurementWorkbench.tsx',import.meta.url),'utf8')
  const store = readFileSync(new URL('../../screens/StorePurchaseRequests.tsx',import.meta.url),'utf8')
  const department = readFileSync(new URL('../../screens/DepartmentRequisitions.tsx',import.meta.url),'utf8')
  const component = readFileSync(new URL('../../components/ProcurementProgress.tsx',import.meta.url),'utf8')
  const styles = readFileSync(new URL('../../procurement-workspace.css',import.meta.url),'utf8')
  assert.match(workbench, /<ProcurementProgress kind="requisition"/)
  assert.match(workbench, /<ProcurementProgress kind="order"/)
  assert.match(department, /<ProcurementProgress kind="store"/)
  assert.match(store, /<ProcurementProgress kind="requisition"/)
  assert.match(component, /aria-current=\{step\.state === 'current' \? 'step'/)
  assert.match(workbench, /aria-label=\{'Prepare LPO for ' \+ reference\}/)
  assert.match(workbench, /setStage\('lpo'\); setLpoQueue\('prepare'\); setForm\(\{ requisition: id\(row\.id\) \}\)/)
  assert.match(workbench, /loadedStage !== 'lpo'/)
  assert.match(workbench, /Back to supplier review/)
  assert.match(styles, /\.axis-procurement-progress-steps\s*\{[^}]*flex-wrap: wrap/)
})
