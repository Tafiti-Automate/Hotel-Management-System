import { useEffect, useId, useRef } from 'react'
import { useApp } from '../state/AppContext'
import { Icon } from './Icon'
import './toast-feedback.css'

export default function ConfirmDialog() {
  const app = useApp()
  const target = app.confirm
  const titleId = useId()
  const messageId = useId()
  const cancelRef = useRef<HTMLButtonElement>(null)
  const panelRef=useRef<HTMLDialogElement>(null)
  const deleteRef = useRef<HTMLButtonElement>(null)
  const previousFocus = useRef<HTMLElement | null>(null)
  const busyRef = useRef(app.confirmBusy)
  const closeRef = useRef(app.closeConfirm)
  busyRef.current = app.confirmBusy
  closeRef.current = app.closeConfirm

  useEffect(() => {
    if (!target) return
    previousFocus.current = document.activeElement as HTMLElement | null
    const panel=panelRef.current
    if(panel&&!panel.open)panel.showModal()
    cancelRef.current?.focus()
    const onKeyDown = (event: KeyboardEvent) => {
      if(event.defaultPrevented||document.querySelector('dialog.axis-system-dialog[open]')||!panel?.matches(':modal')||!panel.contains(document.activeElement))return
      if (event.key === 'Escape') {
        event.preventDefault()
        if (!busyRef.current) closeRef.current()
      }
      if (event.key !== 'Tab') return
      const available = [cancelRef.current, deleteRef.current].filter(
        (button): button is HTMLButtonElement => Boolean(button && !button.disabled),
      )
      if (!available.length) return
      if (event.shiftKey && document.activeElement === available[0]) {
        event.preventDefault()
        available[available.length - 1].focus()
      } else if (!event.shiftKey && document.activeElement === available[available.length - 1]) {
        event.preventDefault()
        available[0].focus()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      if(panel?.open)panel.close()
      previousFocus.current?.focus({preventScroll:true})
    }
  }, [target?.entity, target?.id])

  if (!target) return null
  return <dialog ref={panelRef} className="mc-confirm-dialog axis-native-feedback" onCancel={e=>{e.preventDefault();if(!app.confirmBusy)app.closeConfirm()}} role="alertdialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={messageId} aria-busy={app.confirmBusy}>
      <span className="mc-confirm-icon" aria-hidden="true"><Icon name="delete" size={25}/></span>
      <h2 id={titleId}>Delete record?</h2>
      <p id={messageId}>Delete <strong>{target.name}</strong>? This action cannot be undone. Records used in approved or posted transactions may be protected.</p>
      <div className="mc-confirm-actions">
        <button ref={cancelRef} type="button" onClick={app.closeConfirm} disabled={app.confirmBusy}>Keep record</button>
        <button ref={deleteRef} type="button" className="mc-confirm-danger" onClick={app.doDelete} disabled={app.confirmBusy}>
          {app.confirmBusy ? 'Deleting…' : 'Delete record'}
        </button>
      </div>
  </dialog>
}
