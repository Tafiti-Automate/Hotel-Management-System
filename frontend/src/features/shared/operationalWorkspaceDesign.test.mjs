import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'
const read = relative => readFileSync(new URL('../../'+relative,import.meta.url),'utf8')
test('the design foundation is reused by operational screens rather than replacing role permissions',()=>{
 const source=read('components/OperationalWorkspace.tsx')
 assert.match(source,/aria-pressed=\{option.key===active\}/)
 assert.match(source,/aria-busy=\{loading\}/)
 assert.doesNotMatch(source,/readBackend|createBackendRecord|runBackendAction/)
 for(const name of ['ProcurementWorkbench','FinanceWorkbench','FinancialManagerLpoWorkspace','StoreInventory','InventoryWorkbench','HRWorkspaceKit','FrontOfficeWorkspace','HospitalityWorkspaces','HousekeepingCentre','SupportingDepartment','AccessManagement','SecurityCentre','RetailCheckout','RetailCatalogue','RetailPerformance','RetailReturns','RetailDevices','RetailBarcodeCentre']){
  assert.match(read('screens/'+name+'.tsx'),/from '\.\.\/components\/OperationalWorkspace'/,name)
 }
})
test('recorded status and checklist appearance do not change transition validation',()=>{
 const housekeeping=read('screens/HousekeepingCentre.tsx')
 assert.match(housekeeping,/disabled=\{!completeChecklist\|\|note.trim\(\).length<8\}/)
 assert.match(housekeeping,/onConfirm=\{\(\)=>action\('inspect'\)\}/)
 const departments=read('screens/SupportingDepartment.tsx')
 assert.match(departments,/updateFormRef.current\?\.reportValidity\(\)/)
 assert.match(departments,/if\(lock.current\)return/)
 assert.match(departments,/data&&!readFailed/)
 const styles=read('design-foundation.css')
 assert.match(styles,/@media screen \{[\s\S]*\.axis-operational-checklist/)
 assert.match(styles,/var\(--ds-primary\)/)
})
