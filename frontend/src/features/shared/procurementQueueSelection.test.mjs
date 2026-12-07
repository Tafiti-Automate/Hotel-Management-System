import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {initialDraftSelection,nextQueueOrder} from './procurementQueueSelection.ts'
test('generated LPO drafts open directly and pending approvals do not steal the current selection',()=>{
 assert.deepEqual(initialDraftSelection([{id:'draft1',status:'draft'},{id:'draft2',status:'draft'}]),{order:'draft1'})
 assert.deepEqual(initialDraftSelection([{id:'approved',status:'approved'}]),{})
 assert.equal(nextQueueOrder('current',[{id:'other'}]),'current')
 assert.equal(nextQueueOrder('',[{id:'next'}]),'next')
 assert.equal(nextQueueOrder('',[]),'')
})
test('stage handoff preserves selected requisition and queue is not changed by background approval discovery',()=>{
 const source=readFileSync(new URL('../../screens/ProcurementWorkbench.tsx',import.meta.url),'utf8')
 assert.ok(!source.includes('setForm({}); setMessage(\'\'); setSelectedRecord(null) }, [stage])'))
 assert.ok(!source.includes('knownApprovedOrderIds'))
 assert.ok(source.includes('loading || busy || form.requisition'))
 assert.ok(source.includes('initialDraftSelection(result)'))
 assert.ok(source.includes("lpoQueue===approvalQueue?roleApprovalQueueOrders"))
})
