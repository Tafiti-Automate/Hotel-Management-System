import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {resolve} from 'node:path'

const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const dns=/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/
const slugPattern=/^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$/

export function routeEnvironment(env) {
 const tenant=env.AXIS_TENANT_ID,host=env.AXIS_TENANT_HOST,slug=env.AXIS_BUSINESS_SLUG
 if(!tenant||!uuid.test(tenant)||/[\r\n]/.test(tenant)||!host||host.length>253||!dns.test(host)||/[\r\n]/.test(host)||!slug||!slugPattern.test(slug)||/[\r\n]/.test(slug))throw Error('Set a canonical tenant UUID, exact public hostname and safe business slug (1–32 characters).')
 const profile=env.AXIS_DEPLOYMENT_PROFILE||'retail_preview'
 if(!['retail_preview','combined'].includes(profile))throw Error('Cloud gateway requires retail_preview or combined profile.')
 const brand=env.AXIS_PRODUCT_BRAND||'tafiti'
 if(!['tafiti','i3'].includes(brand))throw Error('Cloud gateway requires tafiti or i3 branding.')
 const reuse=env.AXIS_REUSE_EXISTING_SERVICES||'0'
 if(!['0','1'].includes(reuse)||(reuse==='1'&&profile!=='combined'))throw Error('Existing service reuse is restricted to a dedicated combined installation.')
 const gatewayPort=env.AXIS_GATEWAY_PORT||'8080'
 if(!/^[1-9][0-9]{3,4}$/.test(gatewayPort)||Number(gatewayPort)<1024||Number(gatewayPort)>65535||(reuse==='0'&&gatewayPort!=='8080'))throw Error('Set a valid unprivileged gateway port; only existing-service reuse may change port 8080.')
 const nextPort=gatewayPort==='3000'?'3001':'3000'
 const worker=reuse==='1'?'hotel-backend':'axis-tenant-'+slug
 return {...env,AXIS_SHARED_FRONTEND:'1',AXIS_PRIVATE_WORKER:worker,AXIS_GATEWAY_PORT:gatewayPort,AXIS_NEXT_PORT:nextPort,AXIS_TENANT_ROUTES:JSON.stringify({[host]:{tenantId:tenant,backend:'http://'+worker+':8000',profile,...(reuse==='1'?{reuseExistingServices:true}:{}),...(brand==='i3'?{brand}:{})}}),PORT:nextPort}
}

export function serve() {
 const env=routeEnvironment(process.env)
 const services=[
  spawn('node',['node_modules/next/dist/bin/next','start','--hostname','127.0.0.1','--port',env.AXIS_NEXT_PORT],{env,stdio:'inherit'}),
  spawn('caddy',['run','--config','/app/retail-cloud/Caddyfile','--adapter','caddyfile'],{env,stdio:'inherit'}),
 ]
 let stopping=false
 function stop(code) {
  if(stopping)return
  stopping=true
  process.exitCode=code
  for(const child of services)child.kill('SIGTERM')
  const deadline=setTimeout(()=>{for(const child of services)if(child.exitCode===null)child.kill('SIGKILL')},8000)
  deadline.unref()
 }
 for(const child of services) {
  child.on('error',()=>stop(1))
  child.on('exit',()=>stop(1))
 }
 process.on('SIGTERM',()=>stop(0))
 process.on('SIGINT',()=>stop(0))
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===resolve(process.argv[1])) {
 try{serve()}catch(err){console.error(err.message);process.exitCode=1}
}
