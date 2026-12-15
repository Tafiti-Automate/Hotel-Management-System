export type SaleLine={offer:string;quantity:string}
export type CashRequest={store:string;till:string;lines:SaleLine[];request_key:string;fingerprint:string;tendered:string;confirmed:true;lots_confirmed?:boolean}
export type Pending={version:1;user:string;payload:CashRequest}
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
export function pendingKey(user:string){return 'axis-retail-pending-v1:'+user}
export function parsePending(raw:string|null,user:string):Pending|null{
 if(raw===null)return null
 try{
  const v=JSON.parse(raw),p=v?.payload
  if(v.version!==1||v.user!==user||!p||![p.store,p.till,p.request_key].every(x=>typeof x==='string'&&uuid.test(x))||
     typeof p.fingerprint!=='string'||!/^[0-9a-f]{64}$/.test(p.fingerprint)||p.confirmed!==true||(p.lots_confirmed!==undefined&&typeof p.lots_confirmed!=='boolean')||typeof p.tendered!=='string'||!/^\d{1,13}(\.\d{1,2})?$/.test(p.tendered)||
     !Array.isArray(p.lines)||!p.lines.length||p.lines.length>200||p.lines.some((l:SaleLine)=>!l||typeof l.offer!=='string'||!uuid.test(l.offer)||typeof l.quantity!=='string'||!/^\d{1,6}(\.\d{1,4})?$/.test(l.quantity)||Number(l.quantity)<=0))
    throw new Error('Invalid pending payment')
  return v
 }catch{throw new Error('Pending checkout record is unreadable. Stop taking payments and contact Finance; do not clear browser storage.')}
}
export function amountCents(value:string):number|null{
 if(!/^\d{1,13}(\.\d{1,2})?$/.test(value))return null
 const [whole,fraction='']=value.split('.'),n=Number(whole)*100+Number(fraction.padEnd(2,'0'))
 return Number.isSafeInteger(n)?n:null
}
export function signature(lines:SaleLine[]){return JSON.stringify(lines.map(l=>[l.offer,l.quantity]).sort((a,b)=>a[0].localeCompare(b[0])))}
