import test from 'node:test'
import assert from 'node:assert/strict'
import {retailWorkspaceTheme} from '../../lib/industryModules.ts'
import {operationsLandingFor,canAccessRoute} from '../../lib/access.ts'
const user={name:'QA',role:'Cashier',isSuperuser:false,permissions:['inventory.view_item']}
const retail={...user,deploymentProfile:'retail_preview',industryModules:['core','retail_checkout','retail_catalogue','retail_returns','retail_analytics','retail_devices']}
test('Retail theme is scoped to the authenticated retail profile, not legacy hotels',()=>{
 assert.equal(retailWorkspaceTheme(user,'bar-pos'),false)
 assert.equal(retailWorkspaceTheme({...user,deploymentProfile:'hospitality'},'retail-checkout'),false)
 assert.equal(retailWorkspaceTheme(retail,'retail-checkout'),true)
 assert.equal(retailWorkspaceTheme(retail,'items'),true)
 assert.equal(retailWorkspaceTheme({...retail,industryModules:[...retail.industryModules,'hospitality']},'dashboard'),false)
 assert.equal(retailWorkspaceTheme({...retail,industryModules:[...retail.industryModules,'hospitality']},'retail-catalogue'),true)
})
test('Landing points to real role-authorized checkout and management analytics',()=>{
 assert.equal(operationsLandingFor(retail).route,'retail-checkout')
 assert.equal(operationsLandingFor({...retail,role:'Cost Controller'}).route,'retail-performance')
 assert.equal(operationsLandingFor({...retail,role:'General Manager'}).route,'retail-performance')
 assert.notEqual(operationsLandingFor({...retail,role:'System Administrator',isSuperuser:true}).route,'retail-checkout')
 assert.equal(canAccessRoute(retail,'retail-performance'),false)
 assert.equal(canAccessRoute({...retail,isSuperuser:true},'retail-checkout'),false)
 assert.equal(canAccessRoute(retail,'bar-pos'),false)
 assert.notEqual(operationsLandingFor({...user,role:'Cost Controller'}).route,'retail-performance')
})
