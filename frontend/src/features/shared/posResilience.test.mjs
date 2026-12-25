import test from 'node:test'
import assert from 'node:assert/strict'
import {createBackendRecord,readBackendPayload,runBackendAction,TOKEN_KEY} from '../../lib/api.ts'

const deferred=()=>{let resolve;const promise=new Promise(r=>{resolve=r});return{promise,resolve}}
const storage=()=>{const m=new Map();return{getItem:k=>m.get(k)??null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k)}}
const json=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}})

function browser(t,handler){
 const keys=['window','localStorage','sessionStorage','fetch']
 const old=keys.map(k=>Object.getOwnPropertyDescriptor(globalThis,k))
 const env=process.env.NEXT_PUBLIC_API_BASE_URL
 process.env.NEXT_PUBLIC_API_BASE_URL='/api/v1'
 const local=storage(),session=storage(),calls=[]
 const values=[{setTimeout,clearTimeout},local,session,async(input,init)=>{calls.push({input:String(input),init});return handler(String(input),init)}]
 keys.forEach((k,i)=>Object.defineProperty(globalThis,k,{configurable:true,writable:true,value:values[i]}))
 local.setItem(TOKEN_KEY,'old-token')
 t.after(()=>{
  keys.forEach((k,i)=>old[i]?Object.defineProperty(globalThis,k,old[i]):delete globalThis[k])
  if(env===undefined)delete process.env.NEXT_PUBLIC_API_BASE_URL
  else process.env.NEXT_PUBLIC_API_BASE_URL=env
 })
 return {local,calls}
}

test('two identical POS clicks share one in-flight mutation for the current token',async t=>{
 const gate=deferred()
 const {calls}=browser(t,()=>gate.promise)
 const body={recipe:'r',quantity:'1',client_reference:'LINE-1'}
 const first=runBackendAction('hospitality-pos-checks','c','add-line',body)
 const second=runBackendAction('hospitality-pos-checks','c','add-line',body)
 assert.equal(calls.length,1)
 gate.resolve(json({id:'server-confirmed-line'}))
 assert.deepEqual(await first,await second)
 assert.deepEqual(JSON.parse(calls[0].init.body),body)
})

test('cross-tab token replacement never deduplicates a POS write with another token or reveals its result',async t=>{
 const gate=deferred()
 const {calls,local}=browser(t,(_url,init)=>init.headers.Authorization==='Token old-token'?gate.promise:json({id:'new-scoped-check'}))
 const input={reference:'same-reference'}
 const first=createBackendRecord('hospitality-pos-checks',input)
 const rejected=assert.rejects(first,/Session changed/)
 local.setItem(TOKEN_KEY,'new-token')
 const second=await createBackendRecord('hospitality-pos-checks',input)
 assert.equal(second.id,'new-scoped-check')
 gate.resolve(json({id:'prior-branch-check'}))
 await rejected
 assert.equal(calls.length,2)
 assert.deepEqual(calls.map(row=>row.init.headers.Authorization),['Token old-token','Token new-token'])
})

test('late retail payload body is discarded after session replacement',async t=>{
 const body=deferred(),started=deferred()
 const {local}=browser(t,()=>({ok:true,json:()=>{started.resolve();return body.promise}}))
 const pending=readBackendPayload('retail-checkout/tills')
 const rejected=assert.rejects(pending,/Session changed/)
 await started.promise
 local.setItem(TOKEN_KEY,'new-token')
 body.resolve({tills:[{id:'prior-private-till'}]})
 await rejected
})

test('HTTP 401 rejects the current action and does not repeat it or report success',async t=>{
 const {calls}=browser(t,()=>json({detail:'Session expired'},401))
 await assert.rejects(createBackendRecord('retail-checkout/cash',{request_key:'same-key'}),e=>e.status===401)
 assert.equal(calls.length,1)
})

test('lost mutation response is uncertain and no second cash request is sent implicitly',async t=>{
 const {calls}=browser(t,()=>{throw new TypeError('Failed to fetch')})
 await assert.rejects(createBackendRecord('retail-checkout/cash',{request_key:'saved-key'}),/outcome is unknown/)
 assert.equal(calls.length,1)
 assert.equal(JSON.parse(calls[0].init.body).request_key,'saved-key')
})
