/** In-flight identity verification only. No persistent cache, no retained response. */
export class AsyncReadFlight<T>{
 private active=new Map<string|number,Promise<T>>()
 run(key:string|number,work:()=>Promise<T>):Promise<T>{
  const existing=this.active.get(key)
  if(existing)return existing
  const p=Promise.resolve().then(work).finally(()=>{if(this.active.get(key)===p)this.active.delete(key)})
  this.active.set(key,p)
  return p
 }
 clear(){this.active.clear()}
}

/** Serialize snapshot requests. Requests arriving during a read wait for one
 * fresh subsequent snapshot, never the pre-mutation snapshot already running.
 * Reset detaches old-session work; callers must guard result application. */
type Pending={work:()=>Promise<void>;waiters:{resolve:()=>void;reject:(e:unknown)=>void}[]}
export class RefreshCoordinator{
 private generation=0
 private running=false
 private pending:Pending|null=null
 request(work:()=>Promise<void>):Promise<void>{
  return new Promise((resolve,reject)=>{
   if(this.running){
    if(!this.pending)this.pending={work,waiters:[]}
    else this.pending.work=work
    this.pending.waiters.push({resolve,reject})
   }else{
    this.running=true
    void this.drain({work,waiters:[{resolve,reject}]},this.generation)
   }
  })
 }
 reset(){
  this.generation++
  const p=this.pending
  this.pending=null;this.running=false
  // A detached request must not start in the next account.
  p?.waiters.forEach(w=>w.resolve())
 }
 private async drain(first:Pending,generation:number){
  let next:Pending|null=first
  while(next){
   const batch:Pending=next
   try{await batch.work();batch.waiters.forEach(w=>w.resolve())}
   catch(e){batch.waiters.forEach(w=>w.reject(e))}
   if(generation!==this.generation)return
   next=this.pending;this.pending=null
  }
  this.running=false
 }
}
