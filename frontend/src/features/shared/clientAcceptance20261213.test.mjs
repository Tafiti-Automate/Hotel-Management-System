import assert from 'node:assert/strict'
import {test} from 'node:test'
import {readFileSync} from 'node:fs'
const get=path=>readFileSync(new URL(path,import.meta.url),'utf8')
test('usage groups are routed and role-restricted',()=>{
 const access=get('../../lib/access.ts'), navigation=get('../../lib/navigation.ts')
 assert.ok(access.includes("route === 'usage-groups') return !user.isSuperuser && role === 'cost controller'"))
 assert.ok(navigation.includes("'usage-groups': '/admin/usage-groups'"))
 assert.ok(get('../../components/Sidebar.tsx').includes("route: 'usage-groups', label: 'Usage Groups'"))
 assert.ok(get('../../screens/AppShell.tsx').includes('section="usageGroups"'))
})
test('stocktake variance exposes both download types and print, with numeric headers',()=>{
 const ui=get('../enterprise/OperationsAdmin.tsx').split('export function EnterpriseStocktakeVariance()')[1].split('type EngineGroup')[0]
 for(const marker of ["downloadVariance('xlsx')","downloadVariance('pdf')","Print report","variance-export?output_format=","formatQuantity(r.variance_value)"])assert.ok(ui.includes(marker))
 assert.ok(get('../../components/EnterpriseTable.tsx').includes("textAlign:'right'"))
})
test('physical stocktake exposes controlled reopen and linked correction only',()=>{
 for(const file of ['../enterprise/OperationsAdmin.tsx','../../screens/StoreInventory.tsx']){
 const ui=get(file)
 assert.ok(ui.includes("posted?'create-correction':'reopen'"))
 assert.ok(ui.includes('reason:reason.trim()'))
 }
})
test('report selector groups existing reports and provides a separate receipt-evidence view',()=>{
 const ui=get('../../screens/FinancialReports.tsx')
 assert.ok(ui.includes('<optgroup'))
 assert.ok(ui.includes('asset-receipts?start='))
 assert.ok(ui.includes('asset-acquisitions'))
 assert.ok(ui.includes('confirm_unposted'))
})
