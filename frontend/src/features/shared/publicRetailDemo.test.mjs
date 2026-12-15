import test from 'node:test'
import assert from 'node:assert/strict'
import {initial,reduce,total,expected,products} from './publicRetailDemo.ts'
test('training till sale reduces only in-memory stock and exact change',()=>{
 let s=initial()
 s=reduce(s,{type:'add',sku:products[0].sku});assert.equal(s.basket.length,0)
 s=reduce(s,{type:'open',amount:'50000'})
 s=reduce(s,{type:'add',sku:products[0].sku})
 assert.equal(total(s.basket),4500)
 s=reduce(s,{type:'pay',amount:'4000'});assert.equal(s.receipts.length,0)
 s=reduce(s,{type:'pay',amount:'5000'});assert.equal(s.receipts[0].change,500)
 assert.equal(s.stock[products[0].sku],99);assert.equal(expected(s),54500);assert.equal(s.basket.length,0)
 s=reduce(s,{type:'pay',amount:'5000'});assert.equal(s.receipts.length,1)
 s=reduce(s,{type:'close',amount:'54500'});assert.equal(s.closing,54500);assert.equal(s.open,false)
 assert.equal(initial().stock[products[0].sku],100)
 assert.deepEqual(reduce(s,{type:'reset'}),initial())
})
test('invalid quantity and cash cannot post even in training state',()=>{
 let s=reduce(initial(),{type:'open',amount:'100'})
 s=reduce(s,{type:'quantity',sku:products[0].sku,quantity:101});assert.equal(s.basket.length,0)
 s=reduce(s,{type:'add',sku:'unknown'});assert.equal(s.basket.length,0)
 s=reduce(s,{type:'add',sku:products[0].sku})
 for(const value of ['Infinity','-1','1.5','1e8',''])assert.equal(reduce(s,{type:'pay',amount:value}).receipts.length,0)
 assert.equal(reduce(s,{type:'close',amount:'100'}).open,true)
})
