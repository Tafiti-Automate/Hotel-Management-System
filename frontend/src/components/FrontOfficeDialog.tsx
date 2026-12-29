import {useEffect,useId,useRef,type ReactNode} from 'react'

/** Native modal keeps the current register mounted and the background inert.
 * Only the dialog body scrolls; the title and close action stay visible. */
export default function FrontOfficeDialog({title,subtitle,children,footer,onClose,busy=false,wide=false}:{title:string;subtitle?:string;children:ReactNode;footer?:ReactNode;onClose:()=>void;busy?:boolean;wide?:boolean}){
 const ref=useRef<HTMLDialogElement>(null),titleId=useId()
 useEffect(()=>{
  const panel=ref.current
  if(!panel)return
  const previous=document.activeElement instanceof HTMLElement?document.activeElement:null
  panel.showModal()
  panel.querySelector<HTMLElement>('[data-dialog-initial-focus]:not(:disabled)')?.focus({preventScroll:true})
  return ()=>{
   if(panel.open)panel.close()
   if(previous?.isConnected)previous.focus({preventScroll:true})
  }
 },[])
 return <dialog ref={ref} className={'hs-panel axis-fo-popup'+(wide?' axis-fo-popup-wide':'')} aria-labelledby={titleId} aria-busy={busy} onCancel={event=>{event.preventDefault();if(!busy)onClose()}}>
  <div className="axis-fo-popup-frame">
   <header className="axis-fo-popup-head">
    <div><h2 id={titleId}>{title}</h2>{subtitle&&<p>{subtitle}</p>}</div>
    <button type="button" className="hs-button" aria-label="Close dialog" disabled={busy} onClick={onClose}>✕</button>
   </header>
   <div className="axis-fo-popup-body">{children}</div>
   {footer&&<footer className="axis-fo-popup-foot">{footer}</footer>}
  </div>
 </dialog>
}
