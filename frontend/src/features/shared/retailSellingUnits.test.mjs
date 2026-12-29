import test from 'node:test'
import assert from 'node:assert/strict'
import {sellableQuantity,sellingQuantityIssue,nextScannedQuantity} from './retailSellingUnits.ts'
test('loose items do not make a sellable whole pack, even with an older API',()=>{
 assert.equal(sellableQuantity({weighted:false,available_packs:'0.5000'}),0)
 assert.equal(sellableQuantity({weighted:false,available_packs:'2.8333'}),2)
 assert.equal(sellableQuantity({weighted:true,available_packs:'0.5000'}),.5)
 for(const value of ['NaN','Infinity','-1',''])assert.equal(sellableQuantity({weighted:false,available_packs:value}),0)
})
test('whole units reject decimal quantities without restricting weighed items',()=>{
 assert.equal(sellingQuantityIssue('2.0000',false),null)
 assert.match(sellingQuantityIssue('0.5',false),/whole selling-unit/)
 assert.equal(sellingQuantityIssue('0.5',true),null)
 for(const value of ['','0','-1','1.12345','1000000','1e3','1.'])assert.ok(sellingQuantityIssue(value,true))
})
test('barcode scans cannot silently discard a stock-limit or invalid-quantity failure',()=>{
 const pack={weighted:false,available_packs:'2.8333'}
 assert.equal(nextScannedQuantity(pack,undefined),'1')
 assert.equal(nextScannedQuantity(pack,'1'),'2')
 assert.throws(()=>nextScannedQuantity(pack,'2'),/Not enough/)
 assert.throws(()=>nextScannedQuantity(pack,'1.5'),/whole selling-unit/)
 assert.throws(()=>nextScannedQuantity({...pack,available_packs:'0.5'},undefined),/No complete/)
 assert.equal(nextScannedQuantity({weighted:true,available_packs:'3.5'},'0.125'),'1.125')
 assert.equal(nextScannedQuantity({weighted:true,available_packs:'0.375'},undefined),'')
 assert.throws(()=>nextScannedQuantity({weighted:true,available_packs:'0.375'},'0.25'),/measured stock/)
})
