import {test} from 'node:test'
import assert from 'node:assert/strict'
import {shouldRequestSnapshotResource,resourcesConfirmed,metricDependencies,queueDependencies} from './snapshotReadPlan.ts'
import {readFileSync} from 'node:fs'
test('ordinary model list requests follow verified permission grants, not a role label',()=>{
 const user={permissions:['inventory.view_item','inventory.view_supplieritemprice']}
 assert.equal(shouldRequestSnapshotResource('items',user),true)
 assert.equal(shouldRequestSnapshotResource('prices',user),true)
 for(const resource of ['employees','orders','balances','batches'])assert.equal(shouldRequestSnapshotResource(resource,user),false)
})
test('custom access and unknown policies are still evaluated by the server',()=>{
 for(const resource of ['categories','departments','branches','storeRequisitions','storeReqItems','unknown'])assert.equal(shouldRequestSnapshotResource(resource,{permissions:[]}),true)
 assert.equal(shouldRequestSnapshotResource('orders',{is_superuser:true,permissions:[]}),true)
 assert.equal(shouldRequestSnapshotResource('orders',{}),true)
})
test('restricted and missing resources cannot confirm dashboard metrics',()=>{
 assert.equal(resourcesConfirmed({items:'confirmed'},metricDependencies('Articles')),true)
 assert.equal(resourcesConfirmed({balances:'restricted',stores:'confirmed'},metricDependencies('Stock lines')),false)
 assert.equal(resourcesConfirmed({},metricDependencies('Employees')),false)
 assert.equal(resourcesConfirmed({orders:'confirmed'},metricDependencies('LPO value')),false)
 assert.equal(resourcesConfirmed({storeRequisitions:'confirmed'},queueDependencies('cost_controller')),false)
})
test('startup keeps failure semantics and applies the verified read plan',()=>{
 const api=readFileSync(new URL('../../lib/api.ts',import.meta.url),'utf8')
 const ctx=readFileSync(new URL('../../state/AppContext.tsx',import.meta.url),'utf8')
 assert.match(api,/shouldRequestSnapshotResource\(key,identity\)/)
 assert.match(api,/result.error&&result.status!==403/)
 assert.match(api,/result.status===401/)
 assert.match(ctx,/fetchBackendData\(core,authenticatedIdentity\)/)
 assert.match(ctx,/apiResourceStatus:result.availability/)
})
