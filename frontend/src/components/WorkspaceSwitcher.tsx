import { useEffect, useRef, useState } from 'react'
import { useApp } from '../state/AppContext'
import { fetchManagerWorkspaces, switchManagerWorkspace, captureSessionGuard, type ManagerWorkspace } from '../lib/api'
import { isRetailWorkspace } from '../lib/industryModules'
import { Icon } from './Icon'
import {runGuardedNavigation} from '../features/shared/navigationGuard'
import {systemDialogOpen} from '../lib/systemDialogs'

const label = (sector: ManagerWorkspace['sector']) => sector === 'retail' ? 'Supermarket' : 'Hotel'
const icon = (sector: ManagerWorkspace['sector']) => sector === 'retail' ? 'shopping_cart' : 'hotel'

export default function WorkspaceSwitcher() {
  const app = useApp()
  const [workspaces, setWorkspaces] = useState<ManagerWorkspace[]>([])
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const dialogRef = useRef<HTMLDialogElement>(null)
  const busyRef = useRef(false)
  const combined = app.user.deploymentProfile === 'combined'
  const sector = isRetailWorkspace(app.user) ? 'retail' : 'hospitality'
  const classified = sector === 'retail' || app.user.industryModules?.includes('hospitality')

  useEffect(() => {
    setWorkspaces([])
    if (!combined || !classified || !['general manager', 'financial manager', 'cost controller'].includes(app.user.role.toLowerCase())) return
    let current = true
    const load = () => {
      void fetchManagerWorkspaces().then(options => { if (current) setWorkspaces(options) })
        .catch(() => { if (current) setWorkspaces([]) })
    }
    load()
    window.addEventListener('focus', load)
    return () => { current = false; window.removeEventListener('focus', load) }
  }, [combined, classified, app.user.id, app.user.role])

  const select = async (next: ManagerWorkspace) => {
    if (busyRef.current || next.active || !navigator.onLine) return
    if (app.formSaving || app.confirmBusy || app.form || app.confirm) {
      setError('Finish or close your open form before switching.')
      return
    }
    runGuardedNavigation((resume,requestId)=>!systemDialogOpen()&&window.dispatchEvent(new CustomEvent('hotel:before-navigation',{cancelable:true,detail:{resume,requestId}})),()=>void switchAfterGuard(next),captureSessionGuard())
  }
  const switchAfterGuard = async (next: ManagerWorkspace) => {
    if(busyRef.current||next.active||!navigator.onLine)return
    setError('')
    busyRef.current = true
    setBusy(true)
    try {
      dialogRef.current?.showModal()
      await switchManagerWorkspace(next.sector)
      // Rehydrate at the neutral entry point. The existing authenticated
      // landing logic selects the new branch's allowed routes from scratch.
      window.location.replace('/')
    } catch (cause) {
      dialogRef.current?.close()
      setError(cause instanceof Error ? cause.message : 'Could not switch workspace.')
      setBusy(false)
      busyRef.current = false
    }
  }

  if (!combined || !classified) return null
  const canSwitch = workspaces.length === 2 && workspaces.some(w => w.active && w.sector === sector)
  return <div className="neo-popover-anchor axis-workspace-switcher">
    <button type="button" className="neo-property-chip neo-switch-property" aria-label="Operating workspace"
      disabled={!canSwitch || busy} aria-haspopup={canSwitch ? 'listbox' : undefined}
      aria-expanded={canSwitch ? open : undefined} onClick={() => { setError(''); setOpen(value => !value) }}>
      <Icon name={icon(sector)} size={15} /><span title={app.user.branchName}>{label(sector)} · {app.user.branchName}</span>{canSwitch && <Icon name="expand_more" size={14} />}
    </button>
    {open && canSwitch && <>
      <button type="button" className="neo-popover-backdrop" aria-label="Close workspace selector" onClick={() => setOpen(false)} />
      <div className="neo-context-dropdown" role="listbox" aria-label="Switch operating workspace">
        {workspaces.map(w => <button type="button" role="option" aria-selected={w.active} key={w.sector}
          disabled={w.active || busy} onClick={() => void select(w)}>
          <Icon name={icon(w.sector)} size={16} /> <span>{label(w.sector)} · {w.branch_name}</span>
          {w.active && <Icon name="check" size={14} />}
        </button>)}
        {error && <p role="alert" style={{ padding: '8px 12px', fontSize: 12, margin: 0 }}>{error}</p>}
      </div>
    </>}
    <dialog ref={dialogRef} aria-label="Switching workspace" onCancel={event => event.preventDefault()}
      style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 24, color: 'var(--text)', background: 'var(--bg)' }}>
      <p role="status">Switching workspace…</p>
    </dialog>
  </div>
}
