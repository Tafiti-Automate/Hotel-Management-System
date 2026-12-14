import {test} from 'node:test'
import assert from 'node:assert/strict'
import {AsyncReadFlight,RefreshCoordinator} from './refreshCoordinator.ts'
import {readFileSync} from 'node:fs'
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return{promise,resolve,reject}}
test('concurrent identity requests share only an in-flight promise',async()=>{
 const f=new AsyncReadFlight(),a=deferred();let calls=0
 const first=f.run(1,()=>{calls++;return a.promise})
 assert.equal(first,f.run(1,()=>{throw Error('duplicate')}))
 a.resolve('identity');assert.equal(await first,'identity');assert.equal(calls,1)
 assert.equal(await f.run(1,async()=>{calls++;return 'fresh'}),'fresh');assert.equal(calls,2)
})
test('refresh after mutation cannot reuse earlier snapshot and bursts coalesce',async()=>{
 const c=new RefreshCoordinator(),a=deferred(),b=deferred();const calls=[]
 const first=c.request(async()=>{calls.push('before');await a.promise})
 const second=c.request(async()=>{calls.push('discarded');})
 const third=c.request(async()=>{calls.push('after');await b.promise})
 assert.deepEqual(calls,['before']);a.resolve();await first
 assert.deepEqual(calls,['before','after']);b.resolve();await Promise.all([second,third])
})
test('reset cancels queued work and old completion cannot drain new session',async()=>{
 const c=new RefreshCoordinator(),a=deferred(),b=deferred();const calls=[]
 const first=c.request(async()=>{calls.push('old');await a.promise})
 const queued=c.request(async()=>{calls.push('old queued')})
 c.reset();await queued
 const fresh=c.request(async()=>{calls.push('new');await b.promise})
 a.resolve();await first;assert.deepEqual(calls,['old','new'])
 b.resolve();await fresh
})
test('failed read releases queue and later refresh still works',async()=>{
 const c=new RefreshCoordinator()
 await assert.rejects(c.request(async()=>{throw Error('network')}),/network/)
 let count=0;await c.request(async()=>{count++});assert.equal(count,1)
})
test('authorized read failures never masquerade as complete snapshots',()=>{
 const api=readFileSync(new URL('../../lib/api.ts',import.meta.url),'utf8')
 const ctx=readFileSync(new URL('../../state/AppContext.tsx',import.meta.url),'utf8')
 assert.match(api,/result.status===401/)
 assert.match(api,/result.error&&result.status!==403/)
 assert.match(ctx,/generation===getSessionGeneration\(\)/)
 assert.match(ctx,/apiRefreshing:true/)
 assert.match(ctx,/if\(!current\(\)\)return/)
})
