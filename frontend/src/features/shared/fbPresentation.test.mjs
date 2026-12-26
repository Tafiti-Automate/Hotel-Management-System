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
