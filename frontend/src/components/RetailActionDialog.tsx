import {useCallback,useEffect,useId,useRef,useState} from 'react'
import {AlertTriangle,ShieldCheck,Wallet,X} from 'lucide-react'
import './retail-action-dialog.css'

type Summary={label:string;value:string;emphasis?:boolean}
type ActionOptions={
 title:string;message:string;confirmLabel:string;cancelLabel?:string
 tone?:'primary'|'warning'|'danger';payment?:boolean;summary?:Summary[]
 evidence?:{label:string;placeholder?:string;initial?:string;readOnly?:boolean;minLength?:number;maxLength?:number}
 conditions?:{label:string;options:string[]}
}
type ActionResult={note:string;condition:string}
type Request=ActionOptions&{id:number}

function RetailActionDialog({request,resolve}:{request:Request;resolve:(result:ActionResult|null)=>void}){
 const ref=useRef<HTMLDialogElement>(null),cancel=useRef<HTMLButtonElement>(null),label=useId(),description=useId()
 const [note,setNote]=useState(request.evidence?.initial??''),[condition,setCondition]=useState('')
 const tone=request.tone??'primary',Icon=request.payment?Wallet:tone==='primary'?ShieldCheck:AlertTriangle
 const minimum=request.evidence?.minLength??12
 const valid=(!request.evidence||note.trim().length>=minimum)&&(!request.conditions||request.conditions.options.includes(condition))
 useEffect(()=>{
  const node=ref.current
  if(!node)return
  try{node.showModal();cancel.current?.focus()}catch{resolve(null)}
  return()=>{if(node.open)node.close()}
 },[resolve])
 return <dialog ref={ref} className={'retail-action-dialog tone-'+tone} role={request.evidence||request.conditions?'dialog':'alertdialog'} aria-modal="true" aria-labelledby={label} aria-describedby={description} onCancel={e=>{e.preventDefault();resolve(null)}} onKeyDown={e=>{if(['F2','F4','F7','F12'].includes(e.key)){e.preventDefault();e.stopPropagation()}}}>
  <div className="rad-top"><span className="rad-icon"><Icon size={24} aria-hidden="true"/></span><button type="button" className="rad-close" aria-label="Cancel dialog" onClick={()=>resolve(null)}><X size={20}/></button></div>
  <h2 id={label}>{request.title}</h2>
  <p id={description} className="rad-description">{request.message}</p>
  {request.summary?.length?<dl className="rad-summary">{request.summary.map((item,i)=><div key={i} className={item.emphasis?'rad-emphasis':''}><dt>{item.label}</dt><dd>{item.value}</dd></div>)}</dl>:null}
  {request.conditions&&<label className="rad-field">{request.conditions.label}<select value={condition} onChange={e=>setCondition(e.target.value)} required><option value="">Select condition</option>{request.conditions.options.map(value=><option key={value} value={value}>{value.charAt(0).toUpperCase()+value.slice(1)}</option>)}</select></label>}
  {request.evidence&&<label className="rad-field">{request.evidence.label}<textarea rows={3} value={note} onChange={e=>setNote(e.target.value)} placeholder={request.evidence.placeholder} readOnly={request.evidence.readOnly} maxLength={request.evidence.maxLength??500}/><small>{request.evidence.readOnly?'Previously saved evidence — retained for safe recovery.':note.trim().length+' characters · minimum '+minimum}</small></label>}
  <div className="rad-actions"><button type="button" ref={cancel} className="rad-cancel" onClick={()=>resolve(null)}>{request.cancelLabel??'Cancel'}</button><button type="button" className="rad-confirm" disabled={!valid} onClick={()=>{if(valid)resolve({note:note.trim(),condition})}}>{request.confirmLabel}</button></div>
 </dialog>
}

// One pending decision per screen. Cancellation or unmount never authorizes an action.
export function useRetailActionDialog(){
 const [request,setRequest]=useState<Request|null>(null),sequence=useRef(0)
 const pending=useRef<((result:ActionResult|null)=>void)|null>(null)
 const resolve=useCallback((result:ActionResult|null)=>{
  const complete=pending.current
  if(!complete)return
  pending.current=null;setRequest(null);complete(result)
 },[])
 const ask=useCallback((options:ActionOptions):Promise<ActionResult|null>=>{
  if(pending.current)return Promise.resolve(null)
  return new Promise(complete=>{pending.current=complete;setRequest({...options,id:++sequence.current})})
 },[])
 const isOpen=useCallback(()=>pending.current!==null,[])
 useEffect(()=>()=>{const complete=pending.current;pending.current=null;complete?.(null)},[])
 return {ask,isOpen,open:request!==null,dialog:request?<RetailActionDialog key={request.id} request={request} resolve={resolve}/>:null}
}
