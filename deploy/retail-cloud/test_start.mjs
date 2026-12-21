import test from 'node:test'
import assert from 'node:assert/strict'
import {routeEnvironment} from './start.mjs'

const good={AXIS_TENANT_ID:'12345678-1234-1234-1234-123456789abc',AXIS_TENANT_HOST:'retail.example.test',AXIS_BUSINESS_SLUG:'market-a'}
test('gateway generates exactly one private route from fixed business identity',()=>{
 const env=routeEnvironment({...good,AXIS_TENANT_ROUTES:'{"untrusted":"anything"}',AXIS_PRIVATE_WORKER:'wrong'})
 assert.equal(env.AXIS_SHARED_FRONTEND,'1')
 assert.equal(env.AXIS_PRIVATE_WORKER,'axis-tenant-market-a')
 assert.deepEqual(JSON.parse(env.AXIS_TENANT_ROUTES),{'retail.example.test':{tenantId:good.AXIS_TENANT_ID,backend:'http://axis-tenant-market-a:8000',profile:'retail_preview'}})
})
test('gateway rejects noncanonical and injectable configuration',()=>{
 for(const patch of [{AXIS_TENANT_ID:'invalid'},{AXIS_TENANT_ID:good.AXIS_TENANT_ID+'\n'},{AXIS_TENANT_HOST:'https://retail.example.test'},{AXIS_TENANT_HOST:'market.test\n'},{AXIS_TENANT_HOST:'market.test:8080'},{AXIS_BUSINESS_SLUG:'foo/bar'},{AXIS_BUSINESS_SLUG:'market-'},{AXIS_BUSINESS_SLUG:'market\n'}])assert.throws(()=>routeEnvironment({...good,...patch}))
})

test('combined cloud gateway preserves the exact tenant profile',()=>{
 const env=routeEnvironment({...good,AXIS_DEPLOYMENT_PROFILE:'combined'})
 assert.equal(JSON.parse(env.AXIS_TENANT_ROUTES)['retail.example.test'].profile,'combined')
 assert.throws(()=>routeEnvironment({...good,AXIS_DEPLOYMENT_PROFILE:'hospitality'}))
})

test('I3 branding is an explicit route property, not a global default',()=>{
 const branded=routeEnvironment({...good,AXIS_PRODUCT_BRAND:'i3'})
 const plain=routeEnvironment(good)
 assert.equal(JSON.parse(branded.AXIS_TENANT_ROUTES)[good.AXIS_TENANT_HOST].brand,'i3')
 assert.equal(JSON.parse(plain.AXIS_TENANT_ROUTES)[good.AXIS_TENANT_HOST].brand,undefined)
 assert.throws(()=>routeEnvironment({...good,AXIS_PRODUCT_BRAND:'arbitrary'}))
})

test('reuse mode safely supports the existing Northflank names and frontend port',()=>{
 const env=routeEnvironment({...good,AXIS_DEPLOYMENT_PROFILE:'combined',AXIS_REUSE_EXISTING_SERVICES:'1',AXIS_GATEWAY_PORT:'3000',AXIS_PRODUCT_BRAND:'i3',AXIS_PRIVATE_WORKER:'untrusted'})
 assert.equal(env.AXIS_PRIVATE_WORKER,'hotel-backend')
 assert.equal(env.AXIS_GATEWAY_PORT,'3000')
 assert.equal(env.AXIS_NEXT_PORT,'3001')
 assert.equal(env.PORT,'3001')
 assert.deepEqual(JSON.parse(env.AXIS_TENANT_ROUTES)[good.AXIS_TENANT_HOST],{
  tenantId:good.AXIS_TENANT_ID,backend:'http://hotel-backend:8000',profile:'combined',reuseExistingServices:true,brand:'i3'
 })
 assert.throws(()=>routeEnvironment({...good,AXIS_REUSE_EXISTING_SERVICES:'1'}))
 assert.throws(()=>routeEnvironment({...good,AXIS_GATEWAY_PORT:'3000'}))
 for(const gatewayPort of ['80','65536','3000\n','3000:8080','127.0.0.1','0000'])
  assert.throws(()=>routeEnvironment({...good,AXIS_DEPLOYMENT_PROFILE:'combined',AXIS_REUSE_EXISTING_SERVICES:'1',AXIS_GATEWAY_PORT:gatewayPort}))
 assert.equal(routeEnvironment(good).AXIS_NEXT_PORT,'3000')
 assert.equal(routeEnvironment(good).AXIS_GATEWAY_PORT,'8080')
})
