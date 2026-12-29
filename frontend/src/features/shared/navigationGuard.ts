type NavigationDispatch=(resume:()=>void,requestId:object)=>boolean

/**
 * A guard may cancel now and request another attempt after an asynchronous
 * decision. Re-dispatch to ALL guards rather than bypassing another veto.
 * A resumed request must still belong to the current authenticated session.
 */
export function runGuardedNavigation(dispatch:NavigationDispatch,action:()=>void,isCurrent:()=>boolean):boolean{
 let completed=false,dispatching=false,version=0
 const requestId={}
 const attempt=(deferred=false):boolean=>{
  if(completed||dispatching||(deferred&&!isCurrent()))return false
  const id=++version
  dispatching=true
  let allowed=false
  try{
   allowed=dispatch(()=>{if(id===version)attempt(true)},requestId)
  }finally{dispatching=false}
  if(!allowed)return false
  completed=true
  action()
  return true
 }
 return attempt()
}
