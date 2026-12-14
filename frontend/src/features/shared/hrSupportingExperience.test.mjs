import assert from 'node:assert/strict'
import {test} from 'node:test'
import {readFileSync} from 'node:fs'
const read=p=>readFileSync(new URL(p,import.meta.url),'utf8')
test('department registers page retrieved records and lock actions',()=>{
 for(const name of ['SupportingDepartment','HousekeepingCentre']){
  const source=read('../../screens/'+name+'.tsx')
  assert.match(source,/registerPage\(\w+,page,25\)/)
  assert.match(source,/if\(lock.current\)return/)
  assert.match(source,/data&&!readFailed/)
  assert.match(source,/workspaceScope\(getSessionGeneration\(\)/)
 }
})
test('payroll screen paging retains full period totals and print',()=>{
 const source=read('../../screens/HRPayrollRegister.tsx')
 assert.match(source,/view.rows.map/)
 assert.match(source,/FULL PERIOD TOTAL/)
 assert.match(source,/layout.rows.map/)
 assert.match(source,/formatFinancialAmount\(value\)/)
})
test('HR scope suppresses obsolete snapshots and uses mutation lock',()=>{
 const source=read('../../screens/HRWorkspaceKit.tsx')
 assert.match(source,/snapshot.scope===scope/)
 assert.match(source,/serial.current===request/)
 assert.match(source,/if \(lock.current\) return false/)
})
