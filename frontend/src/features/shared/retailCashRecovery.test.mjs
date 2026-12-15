import test from 'node:test'
import assert from 'node:assert/strict'
import {parsePending,pendingKey,amountCents,signature} from './retailCashRecovery.ts'
const id='12345678-1234-1234-1234-123456789abc'
const p={version:1,user:'cashier-a',payload:{store:id,till:id,request_key:id,lines:[{offer:id,quantity:'1.0000'}],fingerprint:'a'.repeat(64),tendered:'1000.00',confirmed:true}}
test('pending receipt is recoverable only in its cashier scope and malformed evidence fails closed',()=>{
 assert.deepEqual(parsePending(JSON.stringify(p),'cashier-a'),p)
 assert.equal(parsePending(null,'cashier-a'),null)
 assert.notEqual(pendingKey('cashier-a'),pendingKey('cashier-b'))
 assert.throws(()=>parsePending(JSON.stringify(p),'cashier-b'))
 assert.throws(()=>parsePending('{broken','cashier-a'))
 assert.throws(()=>parsePending(JSON.stringify({...p,payload:{...p.payload,confirmed:false}}),'cashier-a'))
})
test('cash amounts use cents rather than floating point subtraction',()=>{
 assert.equal(amountCents('11800.01'),1180001)
 for(const x of ['', '-1','1e3','Infinity','1.005','10000000000000'])assert.equal(amountCents(x),null)
 assert.equal(amountCents('0'),0)
})
test('quote signature invalidates quantity edits',()=>{
 assert.notEqual(signature([{offer:id,quantity:'1'}]),signature([{offer:id,quantity:'2'}]))
})
