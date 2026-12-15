import test from 'node:test'
import assert from 'node:assert/strict'
import {validateScan,compareScans,printableWidth} from './retailDevices.ts'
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
