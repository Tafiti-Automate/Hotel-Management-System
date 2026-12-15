import test from 'node:test'
import assert from 'node:assert/strict'
import {canAccessRoute,operationsLandingFor} from '../../lib/access.ts'
import {sameAuthority} from './sessionAuthority.ts'
import {addDemoProduct,changeDemoQuantity,demoTotals} from './retailPreview.ts'
const cashier={role:'Cashier',isSuperuser:false,permissions:['hospitality.view_poscheck']}
test('retail preview is opt in and hotel cashier access is preserved',()=>{
 assert.equal(canAccessRoute(cashier,'retail-checkout-preview'),false)
 const retail={...cashier,deploymentProfile:'retail_preview'}
 assert.equal(canAccessRoute(retail,'retail-checkout-preview'),true)
 assert.equal(canAccessRoute(retail,'bar-pos'),false)
 assert.equal(canAccessRoute(retail,'front-office-reports'),false)
 assert.equal(operationsLandingFor(retail).route,'retail-checkout')
 assert.equal(canAccessRoute(cashier,'retail-checkout'),false)
 assert.equal(canAccessRoute(retail,'retail-checkout'),true)
 assert.equal(canAccessRoute({...retail,role:'Financial Manager'},'retail-checkout'),false)
 assert.equal(canAccessRoute({...retail,role:'Receptionist'},'retail-checkout-preview'),false)
})
test('profile change invalidates session authority',()=>{
 const a={...cashier,id:'u',branchId:'b',departmentId:'d',isStaff:false}
 assert.equal(sameAuthority(a,{...a,deploymentProfile:'hospitality'}),true)
 assert.equal(sameAuthority(a,{...a,deploymentProfile:'retail_preview'}),false)
})
test('demo barcode basket uses integer quantities and rejects unknown SKUs',()=>{
 let b=addDemoProduct({},'DEMO-001')
 b=addDemoProduct(b,'DEMO-001')
 assert.deepEqual(demoTotals(b),{items:2,amount:9000})
 assert.deepEqual(addDemoProduct(b,'UNKNOWN'),b)
 assert.deepEqual(changeDemoQuantity(b,'DEMO-001',-1),b)
 assert.deepEqual(demoTotals(changeDemoQuantity(b,'DEMO-001',0)),{items:0,amount:0})
})
