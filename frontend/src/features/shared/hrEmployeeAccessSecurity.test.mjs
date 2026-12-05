import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
const read = path => readFileSync(new URL('../../' + path, import.meta.url), 'utf8')
test('employee registration never submits account credentials or custom employee IDs',()=>{
 const ui=read('components/FormDrawer.tsx'),api=read('lib/api.ts'),data=read('lib/data.ts')
 assert.match(ui,/f\.entity === 'employees' && fd\.key === 'employeeCode'/)
 assert.match(ui,/f\.entity === 'employees' && fd\.key === 'password'/)
 assert.match(ui,/seed\.branch = app\.data\.branches\.find/)
 assert.match(ui,/System roles, account identifiers and password resets are controlled/)
 const block=api.slice(api.indexOf("if (entity === 'employees')"),api.indexOf("if (entity === 'supplierItems')"))
 assert.ok(!block.includes('payload.password'));assert.ok(!block.includes('employee_code:'))
 assert.ok(data.includes("key: 'accessStatus'"))
})
