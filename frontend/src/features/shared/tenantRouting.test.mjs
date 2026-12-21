import test from 'node:test'
import assert from 'node:assert/strict'
import {tenantRoute,matchesTenant} from '../../lib/tenantRouting.ts'
const a={tenantId:'12345678-1234-1234-1234-123456789abc',backend:'http://axis-tenant-a:8000',profile:'hospitality'}
const b={tenantId:'12345678-1234-1234-1234-123456789abd',backend:'http://axis-tenant-b:8000',profile:'retail_preview'}
const raw=JSON.stringify({'a.example.test':a,'b.example.test':b})
test('route must be selected by exact registered host and same https origin',()=>{
 assert.deepEqual(tenantRoute(raw,'a.example.test','https://a.example.test'),a)
 assert.deepEqual(tenantRoute(raw,'b.example.test','https://b.example.test'),b)
 for(const [host,origin] of [['a.example.test','https://b.example.test'],['unknown.example.test','https://unknown.example.test'],['a.example.test:443','https://a.example.test'],['a.example.test',null]])assert.equal(tenantRoute(raw,host,origin),null)
 assert.equal(tenantRoute('{','a.example.test','https://a.example.test'),null)
 assert.equal(tenantRoute(JSON.stringify({'a.example.test':{...a,backend:'http://169.254.169.254:8000'}}),'a.example.test','https://a.example.test'),null)
})
test('identity returned by another tenant or industry cannot register a server cookie',()=>{
 assert.equal(matchesTenant({id:'1',tenant_id:a.tenantId,deployment_profile:'hospitality'},a),true)
 assert.equal(matchesTenant({id:'1',tenant_id:b.tenantId,deployment_profile:'retail_preview'},a),false)
 assert.equal(matchesTenant({id:'1',tenant_id:a.tenantId,deployment_profile:'retail_preview'},a),false)
})

test('combined host identity cannot be confused with either single-industry profile',()=>{
 const combined={...a,profile:'combined'}
 const route=tenantRoute(JSON.stringify({'a.example.test':combined}),'a.example.test','https://a.example.test')
 assert.deepEqual(route,combined)
 assert.equal(matchesTenant({id:'1',tenant_id:a.tenantId,deployment_profile:'combined'},route),true)
 assert.equal(matchesTenant({id:'1',tenant_id:a.tenantId,deployment_profile:'hospitality'},route),false)
 assert.equal(matchesTenant({id:'1',tenant_id:a.tenantId,deployment_profile:'retail_preview'},route),false)
})

test('existing Northflank service is accepted only for one explicit combined tenant',()=>{
 const host='i3.example.test',origin='https://'+host
 const reuse={...a,profile:'combined',backend:'http://hotel-backend:8000',reuseExistingServices:true,brand:'i3'}
 const parse=(route)=>tenantRoute(JSON.stringify({[host]:route}),host,origin)
 assert.deepEqual(parse(reuse),reuse)
 assert.equal(parse({...reuse,reuseExistingServices:undefined}),null)
 assert.equal(parse({...reuse,profile:'hospitality'}),null)
 assert.equal(parse({...reuse,profile:'retail_preview'}),null)
 assert.equal(parse({...reuse,backend:'http://hotel-backend.evil.test:8000'}),null)
 assert.equal(parse({...reuse,backend:'http://169.254.169.254:8000'}),null)
 assert.equal(tenantRoute(JSON.stringify({[host]:reuse,'b.example.test':b}),host,origin),null)
 assert.equal(matchesTenant({id:'1',tenant_id:b.tenantId,deployment_profile:'combined'},reuse),false)
})
