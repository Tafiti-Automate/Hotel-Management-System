'use client'

import { useEffect, useId, useRef, useState, type MouseEventHandler } from 'react'
import { Icon } from './Icon'

type ActionTone = 'neutral' | 'danger'
type RowActionProps = {
  label: string
  icon: string
  onClick: MouseEventHandler<HTMLButtonElement>
  disabled?: boolean
  tone?: ActionTone
}

/** The icon is visual only; the explicit, record-specific name is always available. */
export function RowAction({ label, icon, onClick, disabled, tone = 'neutral' }: RowActionProps) {
  return <button type="button" className="axis-row-action" data-tone={tone} aria-label={label} title={label}
    disabled={disabled} onClick={event => { event.stopPropagation(); onClick(event) }}>
    <Icon name={icon} size={17}/>
  </button>
}

/** Secondary record actions use a top-layer popover so scrollable registers cannot clip them. */
export function RowActionMenu({ label, actions }: {label: string; actions: Array<{label: string; icon: string; onClick: () => void; tone?: ActionTone}>}) {
  const id = useId()
  const panel = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!open) return
    const closeOnMove = (event: Event) => {
      if (event.type === 'scroll' && event.target instanceof Node && panel.current?.contains(event.target)) return
      panel.current?.hidePopover()
    }
    window.addEventListener('resize', closeOnMove)
    window.addEventListener('scroll', closeOnMove, true)
    return () => {
      window.removeEventListener('resize', closeOnMove)
      window.removeEventListener('scroll', closeOnMove, true)
    }
  }, [open])
  function position() {
    const rect = trigger.current?.getBoundingClientRect()
    const element = panel.current
    if (!rect || !element) return
    const width = Math.min(250, window.innerWidth - 16)
    const height = actions.length * 44 + 12
    element.style.width = width + 'px'
    element.style.left = Math.max(8, Math.min(window.innerWidth - width - 8, rect.right - width)) + 'px'
    element.style.top = (rect.bottom + height + 8 <= window.innerHeight
      ? rect.bottom + 5 : Math.max(8, rect.top - height - 5)) + 'px'
  }
  return <>
    <button ref={trigger} type="button" className="axis-row-action" aria-label={label} title={label}
      aria-expanded={open} aria-controls={id} popoverTarget={id}
      onClick={event => {event.stopPropagation(); position()}}>
      <Icon name="more_horiz" size={19}/>
    </button>
    <div ref={panel} id={id} className="axis-row-action-menu" popover="auto" role="group" aria-label={label}
      onClick={event=>event.stopPropagation()}
      onToggle={event => {
        const isOpen = event.currentTarget.matches(':popover-open')
        setOpen(isOpen)
        if (isOpen) { position(); event.currentTarget.querySelector('button')?.focus() }
      }}
      onKeyDown={event => {
        // Tab remains native. Escape dismisses the popover and restores its trigger.
        if (event.key === 'Escape') {
          event.stopPropagation(); panel.current?.hidePopover(); trigger.current?.focus()
        }
      }}>
      {actions.map(action => <button key={action.label} type="button" data-tone={action.tone || 'neutral'}
        onClick={event => {event.stopPropagation(); panel.current?.hidePopover(); trigger.current?.focus(); action.onClick()}}>
        <Icon name={action.icon} size={16}/><span>{action.label}</span>
      </button>)}
    </div>
  </>
}
