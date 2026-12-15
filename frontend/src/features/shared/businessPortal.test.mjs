import test from 'node:test'
import assert from 'node:assert/strict'
import {businessDestination,businessPortalEnabled,validBusinessHost} from '../../lib/businessPortal.ts'
const directory=JSON.stringify({'retail-demo':'retail.example.test','hotel-demo':'hotel.example.test'})
test('directory resolves only registered business codes to https login',()=>{
 assert.equal(businessDestination(directory,' Retail-Demo '),'https://retail.example.test/login')
 assert.equal(businessDestination(directory,'hotel-demo'),'https://hotel.example.test/login')
 for(const value of ['https://evil.example','unknown','../hotel-demo','__proto__','constructor',null])assert.equal(businessDestination(directory,value),null)
 for(const host of ['evil.example/path','evil.example:443','user@evil.example','evil.example\n','//evil.example','https://evil.example'])assert.equal(businessDestination(JSON.stringify({'retail-demo':host}),'retail-demo'),null)
 assert.equal(validBusinessHost('http--hotel-frontend--cjk6g5l2c79y.code.run'),true)
})
test('portal is enabled only for the exact provider entry host',()=>{
 assert.equal(businessPortalEnabled('axis.example.test','axis.example.test',directory),true)
 assert.equal(businessPortalEnabled('axis.example.test','hotel.example.test',directory),false)
 assert.equal(businessPortalEnabled('axis.example.test','axis.example.test','{}'),false)
 assert.equal(businessPortalEnabled('axis.example.test','axis.example.test','bad'),false)
})
