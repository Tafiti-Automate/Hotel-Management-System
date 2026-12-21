// Server-only routing contract. No backend URL is obtained from browser input.
export type TenantRoute={tenantId:string;backend:string;profile:'hospitality'|'retail_preview'|'combined';brand?:'tafiti'|'i3';reuseExistingServices?:true}
const hostname=/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/
const id=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
// Keep the normal tenant-worker allowlist. The only exception is the exact
// existing Northflank backend name, explicitly enabled for a single combined
// installation. Neither the hostname nor the upstream comes from browser input.
export function validWorkerBackend(route: Pick<TenantRoute,'backend'|'profile'|'reuseExistingServices'>):boolean {
 if(route.reuseExistingServices===true)return route.profile==='combined'&&route.backend==='http://hotel-backend:8000'
 return route.reuseExistingServices===undefined&&/^http:\/\/axis-tenant-[a-z0-9][a-z0-9-]{0,47}:8000$/.test(route.backend)
}
export function tenantRoute(raw:string,host:string|null,origin:string|null):TenantRoute|null{
 if(!host||host!==host.toLowerCase()||host.length>253||!hostname.test(host)||origin!=='https://'+host)return null
 try{
  const routes=JSON.parse(raw)
  if(!routes||typeof routes!=='object'||Array.isArray(routes)||!Object.hasOwn(routes,host))return null
  const r=routes[host]
  if(!r||typeof r.tenantId!=='string'||!id.test(r.tenantId)||typeof r.backend!=='string'||!validWorkerBackend(r)||!['hospitality','retail_preview','combined'].includes(r.profile))return null
  if(r.reuseExistingServices===true&&Object.keys(routes).length!==1)return null
  if(r.brand!==undefined&&r.brand!=='tafiti'&&r.brand!=='i3')return null
  return {tenantId:r.tenantId,backend:r.backend,profile:r.profile,...(r.reuseExistingServices===true?{reuseExistingServices:true}:{}),...(r.brand===undefined?{}:{brand:r.brand})}
 }catch{return null}
}
export function matchesTenant(identity:{id?:string;tenant_id?:string;deployment_profile?:string},route:TenantRoute):boolean{
 return Boolean(identity.id)&&identity.tenant_id===route.tenantId&&identity.deployment_profile===route.profile
}
