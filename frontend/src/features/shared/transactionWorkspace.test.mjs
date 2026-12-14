import assert from 'node:assert/strict'
import {test} from 'node:test'
import {registerPage,groupByReference,matchesRegister,formatFinancialAmount,isFinancialAmountColumn} from './transactionWorkspace.ts'
test('register paging clamps invalid pages without modifying records',()=>{
 const all=Array.from({length:103},(_,id)=>({id}))
 const page=registerPage(all,99,25)
 assert.deepEqual([page.page,page.pages,page.from,page.to,page.total],[5,5,101,103,103])
 assert.deepEqual(page.rows,all.slice(100));assert.equal(all.length,103)
 assert.equal(registerPage([],2,25).from,0)
})
test('line index and queue search preserve record identity and order',()=>{
 const lines=[{requisition:'a',id:1},{requisition:'b',id:2},{requisition:'a',id:3}]
 assert.deepEqual(groupByReference(lines,'requisition').get('a'),[lines[0],lines[2]])
 assert.ok(matchesRegister('lpo-01',['LPO-01','supplier']))
 assert.equal(matchesRegister('other',['LPO-01']),false)
})
test('unknown amounts never display as zero and precise strings preserve cents',()=>{
 for(const v of [null,undefined,'','  ',false])assert.equal(formatFinancialAmount(v),'—')
 assert.equal(formatFinancialAmount('0'),'0.00')
 assert.equal(formatFinancialAmount('-123456789012345.67'),'-123,456,789,012,345.67')
 assert.equal(formatFinancialAmount('4.1'),'4.10')
 assert.equal(isFinancialAmountColumn('account_code'),false)
 assert.equal(isFinancialAmountColumn('debit'),true)
})
