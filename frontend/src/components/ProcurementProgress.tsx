import { procurementProgress, type ProgressKind, type ProgressState } from '../features/shared/procurementProgress'
import { Icon } from './Icon'

const stateLabels: Record<ProgressState, string> = {
  done: 'Done', current: 'Current', waiting: 'Waiting', skipped: 'Not needed', stopped: 'Stopped',
}

export default function ProcurementProgress({ kind, record, requisitions = [] }: {
  kind: ProgressKind
  record: Record<string, unknown>
  requisitions?: Record<string, unknown>[]
}) {
  const progress = procurementProgress(kind, record, requisitions)
  return (
    <section className="axis-procurement-progress" aria-label="Request progress">
      <div className="axis-procurement-progress-heading">
        <strong>{kind === 'order' ? 'Purchase order progress' : 'Request progress'}</strong>
        <span>Request approval · purchasing · delivery</span>
      </div>
      <ol className="axis-procurement-progress-steps">
        {progress.steps.map((step, index) => <li key={step.label}
          className={'axis-procurement-progress-step is-' + step.state}
          aria-current={step.state === 'current' ? 'step' : undefined}>
          <span className="axis-procurement-progress-number" aria-hidden="true">
            {step.state === 'done' ? <Icon name="check" size={14} /> : step.state === 'skipped' ? '–' : step.state === 'stopped' ? '!' : index + 1}
          </span>
          <span><strong>{step.label}</strong><small>{stateLabels[step.state]}</small></span>
        </li>)}
      </ol>
      <p className="axis-procurement-progress-message" role="status">{progress.message}</p>
    </section>
  )
}
