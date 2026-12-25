import {test} from 'node:test'
import assert from 'node:assert/strict'
import {prepareRoleNavigation,searchRoleNavigation} from './roleNavigation.ts'
import {canAccessRoute,operationsLandingFor} from '../../lib/access.ts'
import {pathForRoute,routeFromPath} from '../../lib/navigation.ts'
import {requiresSharedSnapshot} from './workspaceIsolation.ts'

const hotel=(role,permissions=[])=>({role,permissions,isSuperuser:false,branchId:'hotel',employeeId:'employee',deploymentProfile:'combined',industryModules:['core','hospitality']})
const market=(role,permissions=[])=>({...hotel(role,permissions),branchId:'market',industryModules:['core','retail_catalogue','retail_checkout','retail_returns','retail_analytics','retail_devices']})
const permissions=['hospitality.view_kitchenorderticket','hospitality.change_kitchenorderticket']
const fb=['hospitality.view_postable','hospitality.view_posmembership','hospitality.view_posreservation']
test('home is first, with no duplicate routes or inaccessible items',()=>{
 const groups=[{heading:'Admin',items:[{route:'security-centre',label:'Security Centre'}]},{heading:'Inventory',items:[{route:'stock-on-hand',label:'Stock on hand'},{route:'dashboard',label:'Overview'}]},{heading:'Duplicate',items:[{route:'stock-on-hand',label:'Different name'}]}]
 const permitted=prepareRoleNavigation(groups,'dashboard',r=>r!=='security-centre')
 assert.deepEqual(permitted,[{heading:'Start here',items:[{route:'dashboard',label:'Overview'}]},{heading:'Inventory',items:[{route:'stock-on-hand',label:'Stock on hand'}]}])
 assert.deepEqual(searchRoleNavigation(permitted,'HAND stock').flatMap(g=>g.items.map(i=>i.route)),['stock-on-hand'])
 assert.deepEqual(searchRoleNavigation(permitted,'security'),[])
 assert.equal(groups[1].items.length,2)
 assert.deepEqual(prepareRoleNavigation(groups,'security-centre',()=>false),[])
})
test('Chef and F&B existing screens are gated by exact roles, permissions and hotel modules',()=>{
 const chef=hotel('Chef',permissions),manager=hotel('F&B Manager',fb),bar=hotel('Bar Supervisor',fb)
 assert.equal(operationsLandingFor(chef).route,'kitchen-display')
 assert.equal(operationsLandingFor(manager).route,'pos-operations-management')
 assert.ok(canAccessRoute(bar,'pos-operations-management'))
 for(const actor of [hotel('Chef',[]),hotel('Waiter',permissions),market('Chef',permissions),{...chef,isSuperuser:true},hotel('Chef',['hospitality.view_kitchenorderticket'])])assert.equal(canAccessRoute(actor,'kitchen-display'),false)
 for(const actor of [hotel('F&B Manager',[]),hotel('Chef',fb),market('F&B Manager',fb),{...manager,isSuperuser:true},hotel('Cashier',fb)])assert.equal(canAccessRoute(actor,'pos-operations-management'),false)
 for(const route of ['kitchen-display','pos-operations-management']){assert.equal(routeFromPath(pathForRoute(route)),route);assert.equal(requiresSharedSnapshot(route),false)}
})
test('retail cashier and hotel roles retain their own workspaces',()=>{
 assert.equal(operationsLandingFor(market('Cashier')).route,'retail-checkout')
 assert.equal(operationsLandingFor(hotel('Cashier',['hospitality.view_poscheck'])).route,'bar-pos')
 assert.equal(operationsLandingFor(hotel('Procurement Officer')).route,'dashboard')
 assert.equal(operationsLandingFor(hotel('System Administrator')).route,'dashboard')
})
