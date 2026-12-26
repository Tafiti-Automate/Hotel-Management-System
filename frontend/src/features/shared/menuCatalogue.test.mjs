import test from 'node:test'
import assert from 'node:assert/strict'
import { filterMenu, menuSummary, menuPrice, menuChanges } from './menuCatalogue'
const rows=[
 {id:'1',category:'Drinks',status:'published',selling_price:'5000.00',hidden:false},
 {id:'2',category:'Drinks',status:'published',selling_price:'0',hidden:false},
 {id:'3',category:'Food',status:'draft',selling_price:'1000',hidden:false},
 {id:'4',category:'',status:'published',selling_price:'1000',hidden:true},
]
test('available means published, visible and positively priced',()=>{
 assert.deepEqual(filterMenu(rows,'','available').map(r=>r.id),['1'])
 assert.deepEqual(menuSummary(rows),{total:4,available:1,draft:1,hidden:1})
 assert.deepEqual(filterMenu(rows,'Uncategorized','hidden').map(r=>r.id),['4'])
 assert.equal(filterMenu(rows,'Drinks','published').length,2)
})
test('currency preserves missing and zero separately and formats cents',()=>{
 assert.equal(menuPrice(null),'—')
 assert.equal(menuPrice('0'),'0')
 assert.equal(menuPrice('12000.50'),'12,000.5')
})
test('audit history exposes only changed menu fields',()=>{
 assert.deepEqual(menuChanges({category:'Drinks',hidden:false,selling_price:'5000'},{category:'Drinks',hidden:true,selling_price:'5000'}),[{key:'hidden',before:false,after:true}])
})
test('subcategory filtering is category-scoped and preserves uncategorized items',()=>{
 const menu=[{id:'a',category:'Food',subcategory:'Grills'}, {id:'b',category:'Drinks',subcategory:'Grills'}, {id:'c',category:'Food',subcategory:''}]
 assert.deepEqual(filterMenu(menu,'Food','','Grills').map(r=>r.id),['a'])
 assert.deepEqual(filterMenu(menu,'Food','','No subcategory').map(r=>r.id),['c'])
})
