import assert from 'node:assert/strict'
import {test} from 'node:test'
import {acceptedStoreLines,returnSourceStores,returnArticles} from '../enterprise/supplierReturnSelection.ts'
const lines=[
 {goods_receipt:'g',store:'a',item:'pizza',item_name:'Pizza Boxes',inventory_changes_applied:true,accepted_quantity:'10.0000'},
 {goods_receipt:'g',store:'b',item:'water',item_name:'Water',inventory_changes_applied:true,accepted_quantity:'2.0000'},
 {goods_receipt:'g',store:'a',item:'rejected',inventory_changes_applied:true,accepted_quantity:'0.0000'},
 {goods_receipt:'g',store:'a',item:'unposted',inventory_changes_applied:false,accepted_quantity:'1'},
 {goods_receipt:'other',store:'a',item:'other',inventory_changes_applied:true,accepted_quantity:'1'},
]
test('multi-store receipt uses accepted line destinations, even with no PO header store',()=>{
 assert.deepEqual(returnSourceStores(lines,'g',[{id:'a'},{id:'b'},{id:'c'}]).map(s=>s.id),['a','b'])
 assert.deepEqual(returnArticles(lines,'g','a',[]),[{id:'pizza',name:'Pizza Boxes'}])
 assert.deepEqual(returnArticles(lines,'g','b',[]),[{id:'water',name:'Water'}])
 assert.deepEqual(returnArticles(lines,'g','',[]),[])
 assert.equal(acceptedStoreLines(lines,'g').length,2)
})
test('inactive and unauthorized stores are not suggested',()=>{
 assert.deepEqual(returnSourceStores(lines,'g',[{id:'a',is_active:false},{id:'c'}]),[])
})
