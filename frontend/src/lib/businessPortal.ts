// Server-only business directory. Public business codes are not credentials.
// Never accept an arbitrary destination or a URL from a browser.
const HOST=/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/
const CODE=/^[a-z0-9][a-z0-9-]{0,47}$/

export function validBusinessHost(value:unknown):value is string{
 return typeof value==='string'&&value.length<=253&&HOST.test(value)&&!/[\r\n]/.test(value)
}

export function businessPortalEnabled(configured:string,host:string|null,directory:string):boolean{
 if(!validBusinessHost(configured)||configured!==host)return false
 try{
  const entries=JSON.parse(directory)
  return !!entries&&typeof entries==='object'&&!Array.isArray(entries)&&Object.keys(entries).length>0
 }catch{return false}
}

export function businessDestination(directory:string,code:unknown):string|null{
 if(typeof code!=='string'||code.length>64)return null
 const slug=code.trim().toLowerCase()
 if(!CODE.test(slug)||slug.endsWith('-'))return null
 try{
  const entries=JSON.parse(directory)
  if(!entries||typeof entries!=='object'||Array.isArray(entries)||!Object.hasOwn(entries,slug))return null
  const host=entries[slug]
  if(!validBusinessHost(host))return null
  return 'https://'+host+'/login'
 }catch{return null}
}
