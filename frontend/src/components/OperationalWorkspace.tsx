import { type ReactNode } from 'react'
import { Icon } from './Icon'

export type OperationalTone = 'neutral' | 'good' | 'attention' | 'danger'

export function OperationalHeader({ area, title, description, icon, actions, className = '' }: {
  area: string; title: string; description: string; icon: string; actions?: ReactNode; className?: string
}) {
  return <header className={'axis-operational-header '+className}>
    <span className="axis-operational-icon" aria-hidden="true"><Icon name={icon} size={23}/></span>
    <div className="axis-operational-heading"><span className="axis-operational-area">{area}</span><h1>{title}</h1><p>{description}</p></div>
    {actions && <div className="axis-operational-actions">{actions}</div>}
  </header>
}

export interface QueueOption { key: string; label: string; description: string; icon: string; count?: number; disabled?: boolean }
export function OperationalQueues({ label, options, active, onSelect, loading = false, className = '' }: {
  label: string; options: QueueOption[]; active: string; onSelect: (key: string) => void; loading?: boolean; className?: string
}) {
  const selected = options.find(option => option.key === active)
  return <section className={'axis-operational-queues '+className} aria-label={label} aria-busy={loading}>
    <div className="axis-operational-queue-grid" role="group" aria-label={label}>
      {options.map(option => <button key={option.key} type="button" className="axis-operational-queue" data-count={option.count!==undefined?'yes':'no'} aria-pressed={option.key===active} disabled={option.disabled} onClick={()=>onSelect(option.key)}>
        <span className="axis-operational-queue-icon"><Icon name={option.icon} size={18}/></span>
        <span className="axis-operational-queue-copy"><strong>{option.label}</strong>{option.count!==undefined&&<span className="axis-operational-queue-count">{loading?'—':option.count.toLocaleString('en-UG')}</span>}</span>
        <Icon name="chevron_right" size={16} />
      </button>)}
    </div>
    {selected && <p className="axis-operational-queue-note"><Icon name="info" size={16}/><span>{selected.description}</span></p>}
  </section>
}

export function OperationalMetricGrid({ label, metrics }: {label: string; metrics: Array<{label:string;value:ReactNode;hint?:string;tone?:OperationalTone}>}) {
  return <section className="axis-operational-metrics" aria-label={label}>
    {metrics.map(metric=><article key={metric.label} className="axis-operational-metric" data-tone={metric.tone||'neutral'}>
      <span>{metric.label}</span><strong>{metric.value}</strong>{metric.hint&&<small>{metric.hint}</small>}
    </article>)}
  </section>
}

const statusTones: Record<string, OperationalTone> = {
  complete:'good', completed:'good', inspected:'good', ready:'good', approved:'good',
  returned:'good', paid:'good', posted:'good', closed:'neutral',
  pending:'attention', awaiting_inspection:'attention', unassigned:'attention',
  assigned:'neutral', in_progress:'attention', requested:'attention', reserved:'neutral',
  rejected:'danger', cancelled:'neutral', out_of_order:'danger', rework:'danger',
  urgent:'danger', held:'attention', dirty:'attention', occupied:'neutral',
  reported:'attention', processing:'attention', awaiting_verification:'attention', observed:'attention',
  verified:'good', released:'good', counted:'neutral', charged:'good', waived:'neutral',
  disposal_requested:'attention', disposal_approved:'neutral', disposed:'neutral', partially_released:'attention',
}
export function OperationalStatus({ value, label }: {value:unknown;label?:string}) {
  const key=String(value??'').trim().toLowerCase()
  const text=label||key.replace(/_/g,' ')||'Not recorded'
  return <span className="axis-operational-status" data-tone={statusTones[key]||'neutral'}><i aria-hidden="true"/>{text}</span>
}
