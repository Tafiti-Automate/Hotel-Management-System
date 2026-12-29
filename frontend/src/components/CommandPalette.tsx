import { useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { useApp } from '../state/AppContext'
import { cfg, type EntityKey } from '../lib/data'
import { canAccessRoute } from '../lib/access'
import { Icon } from './Icon'
import RecordDetailDrawer from './RecordDetailDrawer'
import {getPermittedNavigation} from './Sidebar'
import {searchRoleNavigation} from '../features/shared/roleNavigation'
import {useDrawerFocus} from '../lib/useDrawerFocus'
import { captureSessionGuard, errorMessage, fetchCommandDocument, fetchDocumentAuditTimeline, searchGlobalCommands, type GlobalCommandHit } from '../lib/api'

interface SearchRecord {
  entity: EntityKey
  id: string
  title: string
  meta: string
}

export default function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const app = useApp()
  const [query, setQuery] = useState('')
  const [remoteResult,setRemoteResult]=useState<{query:string;scope:string;hits:GlobalCommandHit[];failed?:boolean}>({query:'',scope:'',hits:[]})
  const scope=JSON.stringify([app.user.id,app.user.role,app.user.branchId,app.currentBranch,app.activeModule])
  const scopeRef=useRef(scope);scopeRef.current=scope
  const sameLookup=remoteResult.scope===scope&&remoteResult.query===query.trim()
  const remote=sameLookup?remoteResult.hits:[]
  const remoteFailed=sameLookup&&remoteResult.failed===true
  const [searching, setSearching] = useState(false)
  const [selected, setSelected] = useState<{
    hit: GlobalCommandHit
    record: Record<string, unknown>
    loading:boolean
    error?:string
    activityUnavailable?:boolean
    activityLoading?:boolean
  } | null>(null)
  const detailGeneration=useRef(0)
  const input = useRef<HTMLInputElement>(null)
  const palette = useRef<HTMLElement>(null)
  useDrawerFocus(palette,open,onClose)
  const resultButtons = useRef<Array<HTMLButtonElement | null>>([])

  useEffect(() => {
    if (!open) return
    setQuery('')
  }, [open])

  useEffect(() => {
    const normalized = query.trim()
    if (!open || normalized.length < 2) {
      setRemoteResult({query:'',scope:'',hits:[]})
      setSearching(false)
      return
    }
    let alive = true
    setSearching(true)
    const handle = window.setTimeout(() => {
      void searchGlobalCommands(normalized).then((matches) => {
        if (alive&&scopeRef.current===scope) setRemoteResult({query:normalized,scope,hits:matches})
      }).catch(() => {
        if (alive) setRemoteResult({query:normalized,scope,hits:[],failed:true})
      }).finally(() => {
        if (alive) setSearching(false)
      })
    }, 250)
    return () => { alive = false; window.clearTimeout(handle) }
  }, [query, open,scope])

  useEffect(()=>{detailGeneration.current++;setSelected(null)},[scope])

  const results = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase()
    const routes = searchRoleNavigation(getPermittedNavigation(app),query)
      .flatMap(group=>group.items.map(item=>[item.route,item.label,item.icon||'arrow_forward'] as const))
      .slice(0, normalizedQuery?12:7)
    const records: SearchRecord[] = []

    if (normalizedQuery.length >= 2) {
      Object.entries(app.data).forEach(([entity, rows]) => {
        if (!cfg[entity] || !canAccessRoute(app.user, entity) || records.length >= 12) return
        for (const row of rows || []) {
          const searchableText = Object.values(row)
            .filter((value) => typeof value === 'string' || typeof value === 'number')
            .join(' ')
            .toLowerCase()
          if (searchableText.includes(normalizedQuery)) {
            records.push({
              entity: entity as EntityKey,
              id: String(row.id),
              title: String(row.name || row.reference || row.number || row.id),
              meta: cfg[entity].title,
            })
          }
          if (records.length >= 12) break
        }
      })
    }

    return { routes, records }
  }, [query, app.data, app.user, app.activeModule])

  if (!open && !selected) return null

  const resultCount = results.routes.length + results.records.length + remote.length
  const focusResult = (index: number) => {
    if (!resultCount) return
    resultButtons.current[(index + resultCount) % resultCount]?.focus()
  }
  const openRoute = (route: string, label: string) => {
    app.navTo(route, label)
    onClose()
  }
  const closeDocument=()=>{detailGeneration.current++;setSelected(null)}
  const openDocument = (hit: GlobalCommandHit) => {
    const generation=++detailGeneration.current
    setSelected({hit,record:{id:hit.id,reference:hit.reference},loading:true})
    onClose()
    const currentSession=captureSessionGuard()
    const isCurrent=()=>currentSession()&&scopeRef.current===scope&&detailGeneration.current===generation
    void (async()=>{
      try{
        const record=await fetchCommandDocument(hit)
        if(!isCurrent())return
        const auditKind=hit.kind==='article'?null:hit.kind
        const canRequestActivity=!!auditKind&&/^[0-9a-f-]{36}$/i.test(hit.id)
        setSelected({hit,record,loading:false,activityLoading:canRequestActivity})
        if(auditKind&&canRequestActivity){
          try{
            const audit=await fetchDocumentAuditTimeline(auditKind,hit.id)
            if(isCurrent())setSelected({hit,record:{...record,audit_timeline:audit},loading:false})
          }catch{
            if(isCurrent())setSelected({hit,record,loading:false,activityUnavailable:true})
          }
        }
      }catch(cause){
        if(isCurrent())setSelected({hit,record:{id:hit.id,reference:hit.reference},loading:false,error:errorMessage(cause)})
      }
    })()
  }

  const handleInputKey = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (event.nativeEvent.isComposing) return
    if (event.key === 'Enter' && resultCount) {
      event.preventDefault();resultButtons.current[0]?.click()
    } else if (event.key === 'ArrowDown') {
      event.preventDefault()
      focusResult(0)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      focusResult(resultCount - 1)
    }
  }
  const handleResultKey = (event: ReactKeyboardEvent<HTMLButtonElement>, index: number) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      focusResult(index + 1)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      if (index === 0) input.current?.focus()
      else focusResult(index - 1)
    }
  }

  return <>
    {open && <div className="command-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <section className="command-palette" ref={palette} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Global search">
      <div className="command-input">
        <Icon name="search" size={21} />
        <input
          ref={input}
          data-drawer-initial-focus
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={handleInputKey}
          placeholder="Search PO, GRN, transfer, article or page…"
          aria-label="Search system"
        />
        <button type="button" className="axis-command-close" aria-label="Close global search" onClick={onClose}><Icon name="close" size={18}/><kbd>Esc</kbd></button>
      </div>

      <div className="command-body">
        <div className="command-section-title">Pages</div>
        {results.routes.map(([route, label, icon], index) => <button
          ref={(node) => { resultButtons.current[index] = node }}
          type="button"
          key={route}
          className="command-result"
          onKeyDown={(event) => handleResultKey(event, index)}
          onClick={() => openRoute(route, label)}
        >
          <span><Icon name={icon} size={18} /></span>
          <div><b>{label}</b><small>Open</small></div>
          <Icon name="arrow_forward" size={16} />
        </button>)}

        {results.records.length > 0 && <>
          <div className="command-section-title">Records</div>
          {results.records.map((record, recordIndex) => {
            const index = results.routes.length + recordIndex
            return <button
              ref={(node) => { resultButtons.current[index] = node }}
              type="button"
              key={`${record.entity}-${record.id}`}
              className="command-result"
              onKeyDown={(event) => handleResultKey(event, index)}
              onClick={() => {
                app.openDetail(record.entity, record.id, record.entity)
                onClose()
              }}
            >
              <span><Icon name={cfg[record.entity].icon} size={18} /></span>
              <div><b>{record.title}</b><small>{record.meta}</small></div>
              <Icon name="open_in_new" size={16} />
            </button>
          })}
        </>}

        {remote.length > 0 && <>
          <div className="command-section-title">Live documents & articles</div>
          {remote.map((hit, remoteIndex) => {
            const index = results.routes.length + results.records.length + remoteIndex
            return <button
              ref={(node) => { resultButtons.current[index] = node }}
              type="button"
              key={hit.kind + '-' + hit.id}
              className="command-result"
              onKeyDown={(event) => handleResultKey(event, index)}
              onClick={() => openDocument(hit)}
            >
              <span><Icon name={hit.kind === 'order' ? 'receipt_long' : hit.kind === 'grn' ? 'move_to_inbox' : hit.kind === 'transfer' ? 'sync_alt' : 'inventory_2'} size={18} /></span>
              <div><b>{hit.reference || hit.title}</b><small>{hit.title} · {hit.subtitle}</small></div>
              <Icon name="open_in_new" size={16} />
            </button>
          })}
        </>}
        {searching && <div role="status" className="command-section-title">Searching live records…</div>}
        {!searching&&remoteFailed&&<p className="axis-command-warning" role="status">Live document search is unavailable. Authorized pages and loaded records remain searchable. Change the query or reopen search to retry.</p>}
        {!searching && !remoteFailed && !results.routes.length && !results.records.length && !remote.length && <div className="command-empty">
          <Icon name="search_off" size={25} />
          <b>No results found</b>
          <small>Try a reference, supplier, employee, article or page name.</small>
        </div>}
      </div>

      <footer className="command-footer">
        <span><kbd>↑</kbd><kbd>↓</kbd> Navigate</span>
        <span><kbd>Enter</kbd> Open</span>
        <span>Search respects your role permissions</span>
      </footer>
    </section>
  </div>}
    {selected && <RecordDetailDrawer
      title={selected.hit.title}
      subtitle={selected.hit.reference}
      record={selected.record}
      loading={selected.loading}
      error={selected.error}
      activityUnavailable={selected.activityUnavailable}
      activityLoading={selected.activityLoading}
      onRetry={()=>openDocument(selected.hit)}
      onClose={closeDocument}
    />}
  </>
}
