import assert from 'node:assert/strict'
import {test} from 'node:test'
import {canAccessRoute} from '../../lib/access'
import {pathForRoute,routeFromPath} from '../../lib/navigation'
test('security centre route requires system administration',()=>{
 assert.equal(canAccessRoute({role:'System Administrator',permissions:[],isSuperuser:false},'security-centre'),true)
 assert.equal(canAccessRoute({role:'Cashier',permissions:['audit_logs.view_auditlog'],isSuperuser:false},'security-centre'),false)
 assert.equal(canAccessRoute({role:'General Manager',permissions:[],isSuperuser:false},'security-centre'),false)
 assert.equal(pathForRoute('security-centre'),'/admin/security-centre')
 assert.equal(routeFromPath('/admin/security-centre'),'security-centre')
})
