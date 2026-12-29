import {useEffect,useId,useRef,useState,useSyncExternalStore} from 'react'
import {AlertTriangle,ShieldCheck,Info,X,MessageSquareText} from 'lucide-react'
import {useApp} from '../state/AppContext'
import {useProductBrand} from '../state/ProductBrandContext'
import {currentSystemDialog,subscribeSystemDialogs,setSystemDialogScope,resolveSystemDialog,type SystemDialogRequest} from '../lib/systemDialogs'
import './system-dialog.css'

function SystemDialog({request}:{request:SystemDialogRequest}){
 const ref=useRef<HTMLDialogElement>(null),cancel=useRef<HTMLButtonElement>(null),field=useRef<HTMLTextAreaElement|HTMLInputElement>(null),titleId=useId(),descriptionId=useId()
 const [value,setValue]=useState(request.initial)
 const brand=useProductBrand()
 const isPrompt=request.kind==='prompt',isAlert=request.kind==='alert'
 const valid=!isPrompt||value.trim().length>=request.minimum
 const Icon=request.tone==='danger'||request.tone==='warning'?AlertTriangle:isPrompt?MessageSquareText:isAlert?Info:ShieldCheck
 const finish=(answer:string|boolean|null)=>{
  if(ref.current?.open)ref.current.close()
  resolveSystemDialog(request.id,answer)
 }
 useEffect(()=>{
  const node=ref.current
  if(!node)return
  const previous=document.activeElement instanceof HTMLElement?document.activeElement:null
  try{node.showModal();(isPrompt?field.current:cancel.current)?.focus({preventScroll:true})}
  catch{resolveSystemDialog(request.id,null)}
  return()=>{if(node.open)node.close();if(previous?.isConnected&&!document.querySelector('dialog.axis-system-dialog[open]'))previous.focus({preventScroll:true})}
 },[request.id,isPrompt])
 return <dialog ref={ref} className={'axis-system-dialog tone-'+request.tone} role={isPrompt?'dialog':'alertdialog'} aria-modal="true" aria-labelledby={titleId} aria-describedby={descriptionId}
  onCancel={event=>{event.preventDefault();event.stopPropagation();finish(null)}}
  onKeyDown={event=>{if(['F2','F4','F7','F8','F12'].includes(event.key)){event.preventDefault();event.stopPropagation()}if(event.key==='Escape'){event.preventDefault();event.stopPropagation();finish(null)}}}>
  <div className="asd-head"><span className="asd-icon"><Icon size={24} aria-hidden="true"/></span><span className="asd-brand">{brand.name}</span><button className="asd-close" type="button" aria-label="Close system dialog" onClick={()=>finish(null)}><X size={20}/></button></div>
  <form onSubmit={event=>{event.preventDefault();if(valid)finish(isPrompt?value:true)}}>
   <div className="asd-body"><h2 id={titleId}>{request.title}</h2><p id={descriptionId}>{request.message}</p>
    {isPrompt&&<label className="asd-field">{request.inputMode==='text'?'Details':request.inputMode==='decimal'?'Amount (UGX)':'Receivable number'}
      {request.multiline?<textarea ref={field as React.RefObject<HTMLTextAreaElement>} value={value} onChange={e=>setValue(e.target.value)} rows={3}/>:<input ref={field as React.RefObject<HTMLInputElement>} inputMode={request.inputMode} value={value} onChange={e=>setValue(e.target.value)}/>}
      {request.minimum>0&&<small>{value.trim().length} characters · minimum {request.minimum}</small>}
    </label>}
   </div>
   <div className="asd-actions">{!isAlert&&<button type="button" ref={cancel} className="asd-cancel" onClick={()=>finish(null)}>{request.cancelLabel}</button>}<button ref={isAlert?cancel:undefined} className="asd-confirm" type="submit" disabled={!valid}>{request.confirmLabel}</button></div>
  </form>
 </dialog>
}

export default function SystemDialogHost(){
 const app=useApp()
 const scope=JSON.stringify([app.screen,app.user.id,app.user.role,app.currentBranch,app.route,app.user.branchId])
 const request=useSyncExternalStore(subscribeSystemDialogs,currentSystemDialog,()=>null)
 useEffect(()=>{setSystemDialogScope(scope);return()=>setSystemDialogScope(null)},[scope])
 return request?<SystemDialog key={request.id} request={request}/>:null
}
