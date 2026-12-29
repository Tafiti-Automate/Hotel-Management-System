import { useEffect,useRef,useState } from 'react'
import { useApp } from '../state/AppContext'
import { Icon } from './Icon'
import './toast-feedback.css'

const DURATION=5500
export default function Toast() {
  const app = useApp()
  const message = app.toast
  const closeRef=useRef(app.closeToast);closeRef.current=app.closeToast
  const [hover,setHover]=useState(false),[focus,setFocus]=useState(false)
  const [cycle,setCycle]=useState(0)
  const paused=hover||focus
  useEffect(()=>{
    setHover(false);setFocus(false);setCycle(value=>value+1)
  },[message])
  useEffect(() => {
    if (!message||paused) return
    setCycle(value=>value+1)
    const timeout = window.setTimeout(()=>closeRef.current(), DURATION)
    return () => window.clearTimeout(timeout)
  }, [message,paused])

  if (!message) return null
  return <aside className="mc-feedback-toast" role="status" aria-live="polite" aria-atomic="true" onPointerEnter={()=>setHover(true)} onPointerLeave={()=>setHover(false)} onFocusCapture={()=>setFocus(true)} onBlurCapture={event=>{if(!event.currentTarget.contains(event.relatedTarget))setFocus(false)}} data-paused={paused}>
    <span className="mc-feedback-toast-icon" aria-hidden="true"><Icon name="check_circle" size={22} /></span>
    <div className="mc-feedback-toast-copy">
      <strong>Action completed</strong>
      <span>{message}</span>
    </div>
    <button type="button" onClick={app.closeToast} aria-label="Dismiss notification" title="Dismiss notification">
      <Icon name="close" size={18} />
    </button>
    <span key={cycle} className="mc-feedback-toast-progress" aria-hidden="true" style={{animationDuration:DURATION+'ms',animationPlayState:paused?'paused':'running'}} />
  </aside>
}
