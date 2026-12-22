import test from 'node:test'
import assert from 'node:assert/strict'
import {validateScan,compareScans,printableWidth,receiptDateTime,receiptMoney,receiptTaxLabel,receiptItemCount} from './retailDevices.ts'
test('keyboard wedge keeps leading zeros and rejects malformed codes',()=>{
 assert.equal(validateScan('000123'),'000123')
 assert.throws(()=>validateScan('12 34'))
 assert.throws(()=>validateScan(''))
 assert.throws(()=>validateScan('a'.repeat(101)))
 assert.deepEqual(compareScans('000123',['000123','123','000123']),{count:3,matched:2,mismatched:1})
})
test('thermal layout fits 58 and 80 mm rolls',()=>{
 assert.equal(printableWidth(58),48)
 assert.equal(printableWidth(80),72)
})

test('receipt formats original settlement time in Uganda, not browser timezone',()=>{
 assert.deepEqual(receiptDateTime('2026-12-22T09:09:45Z'),{date:'22 Dec 2026',time:'12:09:45 EAT'})
 assert.deepEqual(receiptDateTime('2026-12-21T22:03:10Z'),{date:'22 Dec 2026',time:'01:03:10 EAT'})
 assert.equal(receiptDateTime('2026-12-22'),null)
 assert.equal(receiptDateTime(),null)
})
test('receipt preserves recorded amounts and distinguishes VAT categories',()=>{
 assert.equal(receiptMoney('66500.00'),'66,500.00')
 assert.equal(receiptMoney('10144.07'),'10,144.07')
 assert.equal(receiptMoney(undefined),'—')
 assert.equal(receiptTaxLabel('standard','18.0000'),'VAT 18%')
 assert.equal(receiptTaxLabel('zero','0'),'Zero-rated')
 assert.equal(receiptTaxLabel('exempt','0'),'Exempt')
 assert.equal(receiptItemCount([{quantity:'1.0000'},{quantity:'4.0000'}]),'5 units · 2 product lines')
 assert.equal(receiptItemCount([{quantity:'1.5000'}]),'1 product line')
})
