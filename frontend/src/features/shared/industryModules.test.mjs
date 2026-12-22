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

test('combined installation opens the correct authenticated operating workspace',()=>{
 const cashier={...base,deploymentProfile:'combined',industryModules:['core','retail_catalogue','retail_checkout','retail_returns','retail_analytics','retail_devices']}
 assert.equal(canAccessRoute(cashier,'retail-checkout'),true)
 assert.equal(operationsLandingFor(cashier).route,'retail-checkout')
 assert.equal(canAccessRoute(cashier,'bar-pos'),false)
 const hotel={...cashier,role:'Receptionist',permissions:['hospitality.view_reservation'],industryModules:['core','hospitality']}
 assert.equal(canAccessRoute(hotel,'front-desk-reservations'),true)
 assert.equal(canAccessRoute(hotel,'retail-checkout'),false)
 assert.equal(canAccessRoute({...cashier,industryModules:undefined},'retail-checkout'),false)
 assert.equal(canAccessRoute({...hotel,industryModules:['core']},'front-desk-reservations'),false)
 assert.equal(sameAuthority(cashier,{...cashier,industryModules:hotel.industryModules}),false)
})

test('barcode centre is restricted to retail cost control and catalogue entitlement',()=>{
 const retail={...base,role:'Cost Controller',deploymentProfile:'combined',industryModules:['core','retail_catalogue']}
 assert.equal(canAccessRoute(retail,'retail-barcodes'),true)
 for(const role of ['Cashier','General Manager','Financial Manager','Store Keeper'])assert.equal(canAccessRoute({...retail,role},'retail-barcodes'),false)
 assert.equal(canAccessRoute({...retail,isSuperuser:true},'retail-barcodes'),false)
 assert.equal(canAccessRoute({...retail,industryModules:['core','hospitality']},'retail-barcodes'),false)
})
