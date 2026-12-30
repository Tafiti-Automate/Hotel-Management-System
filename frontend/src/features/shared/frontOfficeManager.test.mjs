import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { canAccessRoute } from '../../lib/access.ts'
const read = p => readFileSync(new URL('../../'+p,import.meta.url),'utf8')
const routes = ["front-office-dashboard","front-desk-rooms","front-desk-reservations","front-office-arrivals","front-office-inhouse","front-office-departures","front-office-assignments","front-office-housekeeping","front-office-guests","front-office-folios","front-office-cashier","front-office-night-audit","front-office-reports","front-office-config"]
test('All Front Office Manager links resolve to dedicated routes and workspaces', () => {
 const sidebar=read('components/Sidebar.tsx'),nav=read('lib/navigation.ts'),shell=read('screens/AppShell.tsx')
 for (const route of routes) {
   assert.ok(sidebar.includes("route: '"+route+"'"),route)
   assert.ok(nav.includes("'"+route+"'"),route)
   assert.ok(shell.includes(route) || ['front-office-dashboard','front-office-arrivals'].includes(route),route)
 }
})
test('Front Office Manager has all 14 routes; reception also reviews assigned guest folios',()=>{
 const user=role=>({role,isSuperuser:false,branchId:'property-a',employeeId:'assigned-staff',permissions:['hospitality.view_room','hospitality.view_reservation','hospitality.view_roomtype']})
 for(const route of routes){
   assert.equal(canAccessRoute(user('Front Office Manager'),route),true,route)
   assert.equal(canAccessRoute(user('Store Keeper'),route),false,route)
   if(route !== 'front-desk-reservations') {
     assert.equal(canAccessRoute(user('Receptionist'),route),route==='front-office-folios',route)
     assert.equal(canAccessRoute(user('Reservations Agent'),route),false,route)
   }
 }
 for(const role of ['Financial Manager','General Manager']) for(const route of ['front-office-folios','front-office-cashier']) {
   assert.equal(canAccessRoute(user(role),route),true,role+': '+route)
   assert.equal(canAccessRoute({...user(role),employeeId:undefined},route),false,route+' unassigned')
   assert.equal(canAccessRoute({...user(role),deploymentProfile:'combined',industryModules:['core','retail_catalogue']},route),false,route+' retail')
 }
 assert.equal(canAccessRoute({...user('Front Office Manager'),isSuperuser:true},'front-office-cashier'),false)
 // Reception and Reservations Agent are deliberately allowed into the shared
 // reservations desk, but never the management-only rooms, moves or housekeeping.
 assert.equal(canAccessRoute(user('Receptionist'),'front-desk-reservations'),true)
 assert.equal(canAccessRoute(user('Reservations Agent'),'front-desk-reservations'),true)
})
test('Unsafe payments and check-out are not posted from review screens',()=>{
 const ui=read('screens/FrontOfficeWorkspace.tsx')
 assert.match(ui,/runBackendAction\('hospitality-rooms'/)
 assert.match(ui,/runBackendAction\('hospitality-reservations'/)
 assert.doesNotMatch(ui,/createBackendRecord\(/)
 assert.match(ui,/Accommodation Billing & Checkout/)
 assert.match(ui,/Open Hotel Night Audit/)
 const billing=read('screens/AccommodationBilling.tsx')
 assert.match(billing,/frontOffice&&!folio.checkout_blockers.length/)
 assert.match(billing,/Confirm checkout & release room/)
 const audit=read('screens/HotelNightAudit.tsx')
 assert.match(audit,/manager&&selected.status==='submitted'/)
 assert.doesNotMatch(ui,/runBackendAction\('hospitality-reservations',\s*[^\n]+,\s*'check-out'/)
})

test('Front Office Manager role names are normalized consistently for sidebar and routes', () => {
 const access = read('lib/access.ts')
 const sidebar = read('components/Sidebar.tsx')
 assert.match(access, /export function roleKey/)
 assert.match(sidebar, /const role = roleKey\(app\.user\)/)
 assert.match(sidebar, /role === 'front office manager'/)
 const perm = ['hospitality.view_room','hospitality.view_roomtype','hospitality.view_reservation']
 for (const role of ['Front Office Manager','Front_Office_Manager','FRONT-OFFICE MANAGER','Front   Office   Manager']) {
   for (const route of ['front-desk-rooms','front-office-assignments','front-office-housekeeping']) {
     assert.equal(canAccessRoute({role, isSuperuser:false, permissions:perm}, route), true, role + ': ' + route)
   }
 }
})
