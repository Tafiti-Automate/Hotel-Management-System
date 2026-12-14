import {test} from 'node:test'
import assert from 'node:assert/strict'
import {canAccessRoute} from '../../lib/access.ts'
import {routeFromPath,pathForRoute} from '../../lib/navigation.ts'
test('POS report centre is property finance and management only',()=>{
 assert.equal(routeFromPath('/reports/pos'),'pos-report-centre')
 assert.equal(pathForRoute('pos-report-centre'),'/reports/pos')
 for(const role of ['Financial Manager','General Manager','Cost Controller'])assert.equal(canAccessRoute({role,isSuperuser:false,permissions:[]},'pos-report-centre'),true)
 for(const role of ['Cashier','Bar Supervisor','System Administrator'])assert.equal(canAccessRoute({role,isSuperuser:false,permissions:[]},'pos-report-centre'),false)
})
