import test from 'node:test'
import assert from 'node:assert/strict'
import { tableServiceState,tableServiceCounts,openTableCheck,tableChairs } from './fbPresentation'
import { menuGroups } from './menuCatalogue'
test('floor state is authoritative, not a guess from historical or incomplete checks',()=>{
 assert.equal(tableServiceState({}), 'unknown')
 assert.equal(tableServiceState({state:'available'}),'unknown')
 assert.equal(tableServiceState({service_state:'to_clear'}),'to_clear')
 assert.deepEqual(tableServiceCounts([{service_state:'available'},{service_state:'bill_requested'},{service_state:'occupied'},{},{service_state:'to_clear'}]),{available:1,occupied:1,bill_requested:1,to_clear:1,unknown:1})
 assert.equal(openTableCheck({open_check:{id:'check-42'}}),'check-42')
 assert.equal(openTableCheck({open_check:null}),'')
 assert.equal(tableChairs(255),8);assert.equal(tableChairs('4'),4);assert.equal(tableChairs(null),0)
})
test('identically named subcategories do not mix unrelated categories',()=>{
 const groups=menuGroups([{id:'a',category:'Food',subcategory:'Specials'},{id:'b',category:'Drinks',subcategory:'Specials'}],'subcategory')
 assert.equal(groups.length,2)
 assert.equal(groups[0].items[0].id,'b')
})

import { filterServiceTables,filterServiceChecks,orderProgress,ticketAgeLabel } from './fbPresentation'
test('table and check search match only the given scoped records',()=>{
 const tables=[{name:'Garden',code:'T1',service_state:'available'},{name:'Dining room',code:'T2',service_state:'bill_requested'}]
 assert.deepEqual(filterServiceTables(tables,'','garden'),[tables[0]])
 assert.deepEqual(filterServiceTables(tables,'bill_requested','T2'),[tables[1]])
 assert.deepEqual(filterServiceTables(tables,'available','T2'),[])
 const checks=[{reference:'A-100',status:'open',table_reference:'T1'},{reference:'A-101',status:'open',bill_requested_at:'date',table_reference:'T2'},{reference:'A-102',status:'settled'},{reference:'A-103',status:'void'}]
 assert.deepEqual(filterServiceChecks(checks,'open','').map(r=>r.reference),['A-100','A-101'])
 assert.deepEqual(filterServiceChecks(checks,'requested','T2'),[checks[1]])
 assert.deepEqual(filterServiceChecks(checks,'history','').map(r=>r.reference),['A-102','A-103'])
 assert.deepEqual(filterServiceChecks(checks,'all','A-103'),[checks[3]])
})
test('order progress uses confirmed lines and authoritative KOT states, not invented progress',()=>{
 const lines=[{}, {kitchen_ticket:'a'}, {kitchen_ticket:'b'}, {kitchen_ticket:'missing'}, {kitchen_ticket:'c'}, {voided_at:'date'}]
 assert.deepEqual(orderProgress(lines,[{id:'a',status:'processing'},{id:'b',status:'ready'},{id:'c',status:'cancelled'}]),{total:5,draft:1,queued:1,ready:1,unknown:2})
 const now=Date.parse('2026-12-29T13:20:00Z')
 assert.equal(ticketAgeLabel('2026-12-29T13:15:00Z',now),'5 min elapsed')
 assert.equal(ticketAgeLabel('2026-12-29T14:00:00Z',now),'Time unavailable')
 assert.equal(ticketAgeLabel(null,now),'Time unavailable')
})
