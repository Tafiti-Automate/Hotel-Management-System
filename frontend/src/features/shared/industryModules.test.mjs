import test from 'node:test'
import assert from 'node:assert/strict'
import {canAccessRoute,operationsLandingFor} from '../../lib/access.ts'
import {sameAuthority} from './sessionAuthority.ts'
const base={id:'1',tenantId:'tenant-a',role:'Cashier',deploymentProfile:'retail_preview',isSuperuser:false,isStaff:false,branchId:'b',departmentId:'d',permissions:[]}
test('module gates intersect employee role and apply to direct navigation',()=>{
 const limited={...base,industryModules:['core','retail_catalogue','retail_devices']}
 assert.equal(canAccessRoute(limited,'retail-catalogue'),true)
 assert.equal(canAccessRoute(limited,'retail-checkout'),false)
 assert.equal(canAccessRoute(limited,'retail-returns'),false)
 assert.equal(operationsLandingFor(limited).route,'retail-catalogue')
 const full={...base,industryModules:['core','retail_catalogue','retail_checkout','retail_returns','retail_analytics','retail_devices']}
 assert.equal(canAccessRoute(full,'retail-checkout'),true)
 assert.equal(canAccessRoute(full,'retail-performance'),false)
 assert.equal(canAccessRoute({...full,role:'General Manager'},'retail-performance'),true)
 assert.equal(canAccessRoute({...base,deploymentProfile:'hospitality',role:'Front Office Manager',industryModules:['core']},'front-office-dashboard'),false)
})
test('tenant identity and module change invalidate cached authority',()=>{
 const a={...base,industryModules:['core','retail_catalogue']}
 assert.equal(sameAuthority(a,{...a,industryModules:['retail_catalogue','core']}),true)
 assert.equal(sameAuthority(a,{...a,tenantId:'tenant-b'}),false)
 assert.equal(sameAuthority(a,{...a,industryModules:['core']}),false)
})
