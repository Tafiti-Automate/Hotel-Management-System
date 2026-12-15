// Node-only transport. Fetch may replace the Host header with the upstream
// authority. The private Django worker deliberately requires the public
// workspace hostname, so transmit that exact Host using node:http.
import { request } from 'node:http'
import type {TenantRoute} from './tenantRouting'

export type WorkerIdentity={id?:string;tenant_id?:string;deployment_profile?:string}

export function verifyWorkerSession(route:TenantRoute,host:string,token:string):Promise<{status:number;identity:WorkerIdentity|null}> {
 return new Promise((resolve,reject)=>{
  // Revalidate even though caller has already resolved a trusted route.
  if(!/^http:\/\/axis-tenant-[a-z0-9][a-z0-9-]{0,47}:8000$/.test(route.backend)||!/^[a-z0-9.-]+$/.test(host)||!/^[a-zA-Z0-9]{32,128}$/.test(token)){
   reject(new Error('Invalid private worker request'));return
  }
  const req=request(route.backend+'/api/v1/auth/me/',{
   method:'GET',agent:false,signal:AbortSignal.timeout(8000),
   headers:{Host:host,'X-Forwarded-Host':host,'X-Forwarded-Proto':'https',Authorization:'Token '+token,Accept:'application/json'},
  },res=>{
   const status=res.statusCode||502
   if(status!==200){res.resume();resolve({status,identity:null});return}
   const chunks:Buffer[]=[];let size=0
   res.on('data',(chunk:Buffer)=>{
    size+=chunk.length
    if(size>256*1024){res.destroy(new Error('Worker identity exceeds limit'));return}
    chunks.push(chunk)
   })
   res.on('error',reject)
   res.on('aborted',()=>reject(new Error('Worker response aborted')))
   res.on('end',()=>{
    try{
     const value:unknown=JSON.parse(Buffer.concat(chunks).toString('utf8'))
     resolve({status,identity:value&&typeof value==='object'&&!Array.isArray(value)?value as WorkerIdentity:null})
    }catch(error){reject(error)}
   })
  })
  req.on('error',reject)
  req.end()
 })
}
