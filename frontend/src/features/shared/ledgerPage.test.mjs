import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {parseLedgerPage} from './ledgerPage.ts'
test('ledger history is not part of global snapshot',()=>{
 const api=readFileSync(new URL('../../lib/api.ts',import.meta.url),'utf8')
 const endpoints=api.slice(api.indexOf('const endpoints ='),api.indexOf('const entityEndpoints'))
 assert.doesNotMatch(endpoints,/['"]stock-ledger['"]/)
 assert.doesNotMatch(api,/raw\.ledgers/)
 assert.match(api,/result.error&&result.status!==403/)
 assert.match(api,/result.status===401/)
})
test('large ledger page retains full matching count without implying complete history',()=>{
 const value=parseLedgerPage({results:Array.from({length:25},(_,i)=>({id:i})),count:525,next:'next-page',previous:null})
 assert.equal(value.count,525)
 assert.equal(value.results.length,25)
 assert.equal(value.hasNext,true)
 assert.throws(()=>parseLedgerPage([]))
 assert.throws(()=>parseLedgerPage({results:[{}],count:0,next:null,previous:null}))
})
test('ledger route fetches one authorized property page and preserves operational reports',()=>{
 const ui=readFileSync(new URL('../../screens/StockLedgerRegister.tsx',import.meta.url),'utf8')
 assert.match(ui,/store__branch/)
 assert.match(ui,/readBackendPayload<unknown>\('stock-ledger\?'/)
 assert.doesNotMatch(ui,/readBackendRecords/)
 const api=readFileSync(new URL('../../lib/api.ts',import.meta.url),'utf8')
 assert.match(api,/movement: 'reports\/stock-card'/)
})
