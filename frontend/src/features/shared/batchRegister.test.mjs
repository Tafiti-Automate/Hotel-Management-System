import {test} from 'node:test'
import assert from 'node:assert/strict'
import {batchQuery,batchCsv,batchStatus} from './batchRegister.ts'
import {readFileSync} from 'node:fs'
test('batch queries preserve property and filters on every page',()=>{
 const q=new URLSearchParams(batchQuery({branchId:'branch-a',query:' rice ',store:'store-a',from:'2026-12-01',to:'2027-01-01',page:21}))
 assert.equal(q.get('store__branch'),'branch-a')
 assert.equal(q.get('search'),'rice')
 assert.equal(q.get('page'),'21')
 assert.equal(q.get('page_size'),'25')
 assert.equal(q.get('expiry_date__gte'),'2026-12-01')
 assert.equal(q.get('expiry_date__lte'),'2027-01-01')
})
test('batch status and CSV do not fabricate expiry or permit formulas',()=>{
 assert.equal(batchStatus({is_depleted:true}),'Depleted')
 assert.equal(batchStatus({expiry_date:null}),'No expiry recorded')
 assert.ok(batchCsv([{batch_number:'=1+1',item_name:'Rice',remaining_quantity:'2.50'}]).includes('"\'=1+1"'))
})
test('history screens do not depend on shared item collections',()=>{
 for(const path of ['StockLedgerRegister','InventoryBatchRegister']){
  const s=readFileSync(new URL('../../screens/'+path+'.tsx',import.meta.url),'utf8')
  assert.doesNotMatch(s,/app.data.items|app.data.locations/)
  assert.match(s,/readBackendPayload<unknown>/)
 }
})
