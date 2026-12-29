import {captureSessionGuard} from './api'

export type DialogTone='primary'|'warning'|'danger'
type DialogOptions={title?:string;confirmLabel?:string;cancelLabel?:string;tone?:DialogTone;minimum?:number;initial?:string}
export type SystemDialogRequest={id:number;kind:'confirm'|'prompt'|'alert';title:string;message:string;confirmLabel:string;cancelLabel:string;tone:DialogTone;minimum:number;initial:string;inputMode:'text'|'decimal'|'numeric';multiline:boolean}
type Pending={request:SystemDialogRequest;resolve:(answer:string|boolean|null)=>void;current:()=>boolean}
let sequence=0,pending:Pending|null=null
let hostScope:string|null=null
const listeners=new Set<()=>void>()
const publish=()=>{for(const listener of listeners)listener()}
export const subscribeSystemDialogs=(listener:()=>void)=>{listeners.add(listener);return()=>{listeners.delete(listener)}}
export const currentSystemDialog=()=>pending?.request??null
export const systemDialogOpen=()=>pending!==null
export function setSystemDialogScope(scope:string|null){
 if(hostScope!==scope){hostScope=scope;if(pending)resolveSystemDialog(pending.request.id,null)}
}
export function resolveSystemDialog(id:number,answer:string|boolean|null){
 const item=pending
 if(!item||item.request.id!==id)return
 pending=null;publish()
 item.resolve(answer!==null&&item.current()?answer:null)
}
export function dialogPresentation(kind:SystemDialogRequest['kind'],message:string,options:DialogOptions={}){
 const m=message.toLowerCase()
 const discard=/discard|without saving|unsaved/.test(m)
 const dangerous=/irreversible|permanently|delete |revoke|discard|without saving|suspend|void|cancel this|cancel all/.test(m)
 const title=options.title??(kind==='alert'?'Attention required':kind==='prompt'?'Enter required details':discard?'Discard unsaved changes?':/close.*till/.test(m)?'Close cashier till?':/close.*month|month-end close/.test(m)?'Lock accounting period?':/delete/.test(m)?'Delete record?':/confirm actual cash|confirm physical cash|record.*payment/.test(m)?'Confirm payment action':/approve/.test(m)?'Confirm approval':/reject/.test(m)?'Confirm rejection':'Confirm action')
 const confirmLabel=options.confirmLabel??(kind==='alert'?'Understood':kind==='prompt'?'Continue':discard?'Discard changes':/close.*till/.test(m)?'Close till':/delete/.test(m)?'Delete':/approve/.test(m)&&!/reject/.test(m)?'Approve':/reject/.test(m)&&!/approve/.test(m)?'Reject':'Confirm')
 const minimum=options.minimum??Number(m.match(/(?:at least\s+|minimum\s+)(\d+)\s*characters/)?.[1]??m.match(/(\d+)\+\s*characters/)?.[1]??0)
 const inputMode=/amount.*ugx|amount to allocate/.test(m)?'decimal':/select receivable number/.test(m)?'numeric':'text'
 return {title,confirmLabel,cancelLabel:options.cancelLabel??(discard?'Keep editing':'Cancel'),tone:options.tone??(dangerous?'danger':kind==='alert'?'warning':'primary'),minimum,initial:options.initial??'',inputMode:inputMode as SystemDialogRequest['inputMode'],multiline:inputMode==='text'}
}
function requestDialog(kind:SystemDialogRequest['kind'],message:string,options:DialogOptions={}):Promise<string|boolean|null>{
 // Refuse concurrent or out-of-context requests. No invisible browser fallback and no auto-approval.
 if(!hostScope||pending||typeof window==='undefined')return Promise.resolve(null)
 const scope=hostScope,session=captureSessionGuard()
 const current=()=>hostScope===scope&&session()
 return new Promise(resolve=>{
  pending={request:{id:++sequence,kind,message,...dialogPresentation(kind,message,options)},resolve,current}
  publish()
 })
}
export async function confirmAction(message:string,options?:DialogOptions):Promise<boolean>{return await requestDialog('confirm',message,options)===true}
export async function promptAction(message:string,options?:DialogOptions):Promise<string|null>{const result=await requestDialog('prompt',message,options);return typeof result==='string'?result:null}
export async function notifyAction(message:string,options?:DialogOptions):Promise<void>{await requestDialog('alert',message,options)}
