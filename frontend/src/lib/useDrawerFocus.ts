import { useEffect, useRef, type RefObject } from 'react'

const FOCUSABLE='summary,button:not(:disabled),a[href],input:not(:disabled):not([type="hidden"]),select:not(:disabled),textarea:not(:disabled),[tabindex]:not([tabindex="-1"]),[contenteditable="true"]'
function visible(el:HTMLElement){return el.isConnected&&el.getClientRects().length>0&&!el.closest('[inert],[aria-hidden="true"],[hidden]')&&getComputedStyle(el).visibility!=='hidden'}
function topModal(){
  const dialogs=Array.from(document.querySelectorAll<HTMLElement>('[aria-modal="true"]')).filter(visible)
  return dialogs.at(-1)
}
function focusables(el:HTMLElement){return Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(n=>visible(n)&&n.tabIndex>=0)}

/** Keep the existing workspace mounted; restore focus without scrolling it. */
export function useDrawerFocus<T extends HTMLElement>(ref:RefObject<T|null>,open:boolean,onClose:()=>void,busy=false,focusFirstField=false){
  const state=useRef({onClose,busy})
  state.current={onClose,busy}
  useEffect(()=>{
    const panel=ref.current
    if(!open||!panel)return
    const previous=document.activeElement instanceof HTMLElement?document.activeElement:null
    if(topModal()===panel){
      const firstField=focusFirstField?focusables(panel).find(el=>el.matches('input:not([type=file]):not([type=checkbox]):not([type=radio]):not([readonly]),select,textarea:not([readonly])')):undefined
      const preferred=panel.querySelector<HTMLElement>('[data-drawer-initial-focus]')||firstField
      ;(preferred&&visible(preferred)?preferred:panel).focus({preventScroll:true})
    }
    const handler=(event:KeyboardEvent)=>{
      if(event.defaultPrevented||event.isComposing||topModal()!==panel)return
      if(event.key==='Escape'){
        event.preventDefault()
        if(!state.current.busy)state.current.onClose()
        return
      }
      if(event.key!=='Tab')return
      const elements=focusables(panel)
      const first=elements[0],last=elements.at(-1),active=document.activeElement
      if(!first||!last){event.preventDefault();panel.focus({preventScroll:true});return}
      if(!panel.contains(active)||active===panel||(event.shiftKey&&active===first)||(!event.shiftKey&&active===last)){
        event.preventDefault();(event.shiftKey?last:first).focus({preventScroll:true})
      }
    }
    window.addEventListener('keydown',handler)
    return ()=>{
      window.removeEventListener('keydown',handler)
      // Don't steal focus from an independently opened confirmation/feedback dialog.
      if(previous&&visible(previous)){
        const current=topModal()
        if(!current||current===panel||current.contains(previous))previous.focus({preventScroll:true})
      }
    }
  },[open,ref])
}
