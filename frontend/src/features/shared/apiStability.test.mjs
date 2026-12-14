import {test} from 'node:test'
import assert from 'node:assert/strict'
import {fetchAccounts,fetchCurrentUser,TOKEN_KEY} from '../../lib/api.ts'

const deferred=()=>{let resolve;const promise=new Promise(r=>{resolve=r});return{promise,resolve}}
const storage=()=>{const data=new Map();return{getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,String(v)),removeItem:k=>data.delete(k)}}
const json=(body,status=200,headers={})=>new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json',...headers}})

function browser(t,handler){
 const keys=['window','localStorage','sessionStorage','fetch']
 const old=keys.map(k=>Object.getOwnPropertyDescriptor(globalThis,k))
 const env=process.env.NEXT_PUBLIC_API_BASE_URL
 process.env.NEXT_PUBLIC_API_BASE_URL='/api/v1'
 const local=storage(), session=storage()
 const calls=[]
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

test('paginated accounts preserve order and the same credential',async t=>{
 let page=0
 const {calls}=browser(t,()=>++page===1?json({results:[{id:'a'}],next:'https://backend.invalid/api/v1/users/?page=2'}):json({results:[{id:'b'}],next:null}))
 assert.deepEqual(await fetchAccounts(),[{id:'a'},{id:'b'}])
 assert.equal(calls.length,2)
 assert.equal(calls[1].input,'/api/v1/users/?page=2')
 assert.ok(calls.every(c=>c.init.headers.Authorization==='Token old-token'))
})

test('a session change discards a delayed page and prevents subsequent reads',async t=>{
 const gate=deferred()
 const {local,calls}=browser(t,()=>gate.promise)
 const pending=fetchAccounts()
 const rejected=assert.rejects(pending,/Session changed/)
 local.setItem(TOKEN_KEY,'replacement-token')
 gate.resolve(json({results:[{id:'private'}],next:'/api/v1/users/?page=2'}))
 await rejected
 assert.equal(calls.length,1)
})

test('pagination limit rejects rather than returning partial records',async t=>{
 const {calls}=browser(t,()=>json({results:[{id:'a'}],next:'/api/v1/users/?page=2'}))
 await assert.rejects(fetchAccounts(),/safe pagination limit/)
 assert.equal(calls.length,20)
})

test('server errors preserve support references and never return empty success',async t=>{
 browser(t,()=>json({detail:'internal'},503,{'X-Request-ID':'stability-503'}))
 await assert.rejects(fetchAccounts(),/Support reference: stability-503/)
})

test('a new cross-tab credential does not join old identity verification',async t=>{
 const firstResponse=deferred(), started=deferred()
 const {local,calls}=browser(t,(url,init)=>{
  if(url==='/api/session')return json({})
  if(init.headers.Authorization==='Token old-token'){started.resolve();return firstResponse.promise}
  return json({id:'new-user',username:'new-user'})
 })
 const first=fetchCurrentUser()
 const rejected=assert.rejects(first,/Session changed/)
 await started.promise
 local.setItem(TOKEN_KEY,'replacement-token')
 const second=fetchCurrentUser()
 assert.notEqual(first,second)
 const fresh=await second
 assert.equal(fresh.id,'new-user')
 firstResponse.resolve(json({id:'old-user'}))
 await rejected
 assert.equal(calls.filter(c=>c.input.endsWith('/auth/me/')).length,2)
 assert.equal(JSON.parse(local.getItem('hms_user')).id,'new-user')
})
