import {test} from 'node:test'
import assert from 'node:assert/strict'
import {canAccessRoute} from '../../lib/access.ts'
import {pathForRoute,routeFromPath} from '../../lib/navigation.ts'
import {requiresSharedSnapshot} from './workspaceIsolation.ts'
const route='front-office-guest-services'
const hotel=(role,permissions=[])=>({role,permissions,isSuperuser:false,branchId:'hotel',employeeId:'employee',deploymentProfile:'combined',industryModules:['core','hospitality']})
test('guest services is a hotel property-scoped operational route',()=>{
 for(const role of ['Receptionist','Front Office Manager']) {
  assert.equal(canAccessRoute(hotel(role,['hospitality.view_reservation']),route),true)
  assert.equal(canAccessRoute(hotel(role),route),false)
 }
 for(const role of ['Housekeeping Supervisor','Engineering Supervisor','Laundry Supervisor','F&B Manager','General Manager'])assert.equal(canAccessRoute(hotel(role),route),true)
 for(const role of ['Reservations Agent','Housekeeper','Cashier','Procurement Manager','System Administrator','Store Keeper'])assert.equal(canAccessRoute(hotel(role,['hospitality.view_reservation']),route),false)
 const receptionist=hotel('Receptionist',['hospitality.view_reservation'])
 for(const actor of [{...receptionist,isSuperuser:true},{...receptionist,employeeId:null},{...receptionist,branchId:null},{...receptionist,industryModules:['core','retail_catalogue','retail_checkout']}])assert.equal(canAccessRoute(actor,route),false)
 assert.equal(pathForRoute(route),'/front-desk/guest-services')
 assert.equal(routeFromPath(pathForRoute(route)),route)
 assert.equal(requiresSharedSnapshot(route),false)
})
