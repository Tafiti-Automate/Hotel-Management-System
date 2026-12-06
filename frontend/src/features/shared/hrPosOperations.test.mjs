import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const read=path=>readFileSync(new URL('../../'+path,import.meta.url),'utf8')
test('HR entry actions remain route and permission gated, salary setup precedes calculation',()=>{
 const hr=read('screens/HRDashboard.tsx'),payroll=read('screens/HRPayrollWorkspace.tsx')
 assert.match(hr,/canAccessRoute\(app.user,route\)/)
 assert.match(hr,/employees.add_attendancerecord/)
 assert.match(hr,/filter\(t=>t.allowed\)/)
 assert.ok(payroll.indexOf('id="employee-salary-profiles"')<payroll.indexOf('confirmLabel="Calculate payroll"'))
 assert.match(payroll,/const canApprove=finance/)
})
test('POS till is restricted to owning cashier and selected outlet; check filter does not alter source records',()=>{
 const pos=read('screens/HospitalityWorkspaces.tsx')
 assert.match(pos,/val\(row.cashier\)===app.user.employeeId/)
 assert.match(pos,/val\(ownOpenTill.outlet\)===outlet/)
 assert.match(pos,/const filteredChecks=selectedChecks.filter/)
 assert.match(pos,/filteredChecks.map/)
 assert.match(pos,/aria-pressed=\{posPane==='cashier'\}/)
 assert.match(pos,/bill_fingerprint:visibleBill.bill_fingerprint/)
})
