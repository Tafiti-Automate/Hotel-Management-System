import {test} from 'node:test'
import assert from 'node:assert/strict'
import {exactMenuItem,matchesPendingLine,mergeConfirmedLine} from './posDraftInteraction.ts'
const draft={key:'k',reference:'LINE-01',check:'c1',outlet:'o1',recipe:'r1',quantity:'1',note:'no onions',price:'25000',name:'Burger'}
const line={id:'l1',pos_check:'c1',client_reference:'LINE-01',recipe:'r1',quantity:'1.0000',order_note:'no onions',unit_price_snapshot:'25000.00'}
test('only exact unique menu name is accepted from keyboard',()=>{
 assert.equal(exactMenuItem([{name:'Burger'},{name:'Burger meal'}],' BURGER ').name,'Burger')
 assert.equal(exactMenuItem([{name:'Burger'},{name:'Burger meal'}],'burg'),undefined)
 assert.equal(exactMenuItem([{name:'Burger'},{name:'burger'}],'burger'),undefined)
})
test('uncertain addition can only reconcile the exact reference and payload',()=>{
 assert.ok(matchesPendingLine(line,draft))
 for(const other of [{...line,client_reference:'LINE-02'},{...line,pos_check:'c2'},{...line,quantity:'2'},{...line,order_note:''},{...line,unit_price_snapshot:'30000'}])assert.equal(matchesPendingLine(other,draft),false)
})
test('confirmed replay merges by ID without duplicating the basket',()=>{
 assert.deepEqual(mergeConfirmedLine([],line),[line])
 assert.deepEqual(mergeConfirmedLine([line],{...line,voided_at:'later'}),[{...line,voided_at:'later'}])
})
