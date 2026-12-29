import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { useDrawerFocus } from '../lib/useDrawerFocus'
import { chipStyleFor, statusPresentation } from '../lib/theme'
import { Icon } from './Icon'
import { Avatar } from './Avatar'
import { describeRecord, formatDetail, humaniseDetail, isRecord, normalizedKey, visibleDetailKey, type DetailRecord } from '../features/shared/recordPresentation'

interface RecordDetailDrawerProps {
  title: string
  record: DetailRecord
  onClose: () => void
  subtitle?: string
  preferredKeys?: string[]
  labels?: Record<string, string>
  actions?: ReactNode
  loading?:boolean
  error?:string
  onRetry?:()=>void
  activityUnavailable?:boolean
  activityLoading?:boolean
}
type Tab = 'overview'|'related'|'activity'

export default function RecordDetailDrawer({
  title, record, onClose, subtitle, preferredKeys = [], labels = {},
  actions,loading=false,error='',onRetry,activityUnavailable=false,activityLoading=false,
}: RecordDetailDrawerProps) {
  const drawerRef=useRef<HTMLElement>(null)
  const bodyRef=useRef<HTMLDivElement>(null)
  const tabRef=useRef<HTMLDivElement>(null)
  const id=useId()
  useDrawerFocus(drawerRef,true,onClose)
  const [tab,setTab]=useState<Tab>('overview')
  const [query,setQuery]=useState('')
  const view=describeRecord(record,preferredKeys)
  const tabs: Array<{id:Tab;label:string;icon:string;count?:number}>=[
    {id:'overview',label:'Overview',icon:'description'},
    ...(view.related.length?[{id:'related' as const,label:'Related records',icon:'layers',count:view.related.reduce((count,key)=>count+(Array.isArray(record[key])?(record[key] as unknown[]).length:1),0)}]:[]),
    ...(view.hasAudit||view.recordedDates.length||activityUnavailable||activityLoading?[{id:'activity' as const,label:'Activity',icon:'history',count:view.timeline.length||undefined}]:[]),
  ]
  const active=tabs.some(t=>t.id===tab)?tab:'overview'
  const status=typeof record.status==='string'?record.status:''
  const name=subtitle||String(record.name||view.reference||record.id||title)
  const showReference=view.reference&&view.reference!==name
  const labelFor=(key:string)=>labels[key]||humaniseDetail(key)
  const term=query.trim().toLocaleLowerCase()
  const fields=view.simple.filter(key=>!term||[labelFor(key),formatDetail(record[key],key)].some(value=>value.toLocaleLowerCase().includes(term)))
  useEffect(()=>{setTab('overview');setQuery('')},[title,record.id])
  useEffect(()=>{if(bodyRef.current)bodyRef.current.scrollTop=0},[active])
  const selectTab=(next:Tab,focus=false)=>{
    setTab(next)
    if(focus)tabRef.current?.querySelector<HTMLButtonElement>('[data-tab="'+next+'"]')?.focus()
  }

  return <>
    <div className="record-detail-backdrop" onMouseDown={event=>{if(event.target===event.currentTarget)onClose()}}/>
    <aside ref={drawerRef} tabIndex={-1} className="record-detail-drawer axis-record-detail" role="dialog" aria-modal="true" aria-label={/details$/i.test(title)?title:title+' details'} aria-busy={loading}>
      <header className="axis-detail-header">
        <div className="axis-detail-identity">
          {record.photo||record.photoUrl||record.photo_url
            ? <Avatar src={String(record.photo||record.photoUrl||record.photo_url)} name={name} size={48} radius={10}/>
            : <span className="axis-detail-mark"><Icon name="description" size={23}/></span>}
          <div className="axis-detail-heading"><p>{title}</p><h2>{name}</h2>
            {!loading&&!error&&showReference&&<span className="axis-detail-reference">{view.reference}</span>}
          </div>
          <button type="button" onClick={onClose} title="Close details" aria-label="Close details" data-drawer-initial-focus className="axis-detail-close"><Icon name="close" size={19}/></button>
        </div>
        {!loading&&!error&&<div className="axis-detail-header-meta">
          {status&&<span style={chipStyleFor(status)}>{statusPresentation(status).label}</span>}
          <span className="axis-detail-context"><Icon name="verified_user" size={14}/> {actions?'Record details':'Record view'}</span>
        </div>}
      </header>
      {!loading&&!error&&<div className="axis-detail-tabs" ref={tabRef} role="tablist" aria-label="Record detail sections">
        {tabs.map((item,index)=><button key={item.id} id={id+'-'+item.id} type="button" role="tab" data-tab={item.id}
          aria-selected={active===item.id} aria-controls={id+'-panel-'+item.id} tabIndex={active===item.id?0:-1}
          onClick={()=>selectTab(item.id)} onKeyDown={event=>{
            const step=event.key==='ArrowRight'?1:event.key==='ArrowLeft'?-1:0
            const next=step?tabs[(index+step+tabs.length)%tabs.length]:event.key==='Home'?tabs[0]:event.key==='End'?tabs.at(-1):undefined
            if(next){event.preventDefault();selectTab(next.id,true)}
          }}><Icon name={item.icon} size={16}/><span>{item.label}</span>{item.count!==undefined&&<small>{item.count}</small>}</button>)}
      </div>}
      <div ref={bodyRef} className="axis-detail-body">
        {loading?<div className="axis-document-skeleton" role="status" aria-label="Loading authorised document details">{Array.from({length:6},(_,i)=><span key={i}/>)}</div>
        :error?<div className="axis-detail-error" role="alert"><Icon name="error_outline" size={21}/><div><h3>Record unavailable</h3><p>{error}</p>{onRetry&&<button type="button" className="mc-action" onClick={onRetry}>Retry</button>}</div></div>
        :<>{tabs.map(item=><section role="tabpanel" key={item.id} id={id+'-panel-'+item.id} aria-labelledby={id+'-'+item.id} hidden={active!==item.id} tabIndex={active===item.id?0:-1}>
          {item.id==='overview'&&<>
            <div className="axis-detail-section-head"><div><h3>Record information</h3><p>{view.simple.length} fields available</p></div></div>
            {view.simple.length>7&&<div className="axis-detail-search"><Icon name="search" size={17}/><input type="search" aria-label="Find a record field" placeholder="Find a field or value…" value={query} onChange={event=>setQuery(event.target.value)}/>{query&&<button type="button" aria-label="Clear field search" onClick={()=>setQuery('')}><Icon name="close" size={16}/></button>}</div>}
            <dl className="axis-detail-fields">{fields.map(key=><div key={key} className="axis-detail-field"><dt>{labelFor(key)}</dt><dd>{normalizedKey(key)==='status'&&typeof record[key]==='string'?<span style={chipStyleFor(String(record[key]))}>{statusPresentation(String(record[key])).label}</span>:formatDetail(record[key],key)}</dd></div>)}</dl>
            {!fields.length&&<div className="axis-detail-empty">{term?'No fields match your search.':'No record fields were returned.'}{term&&<button type="button" className="mc-action" onClick={()=>setQuery('')}>Clear search</button>}</div>}
          </>}
          {item.id==='related'&&<><div className="axis-detail-section-head"><div><h3>Related records</h3><p>Information returned with this record.</p></div></div>{view.related.map(key=><DetailCollection key={key} title={labelFor(key)} value={record[key]}/>)}</>}
          {item.id==='activity'&&<>
            <div className="axis-detail-section-head"><div><h3>Activity history</h3><p>Server-recorded events only.</p></div></div>
            {activityLoading&&<div className="axis-detail-notice" role="status"><Icon name="history" size={17}/> Loading recorded activity…</div>}
            {activityUnavailable&&<div className="axis-detail-notice"><Icon name="info" size={17}/> Audit history is unavailable for this record or your role.</div>}
            {view.hasAudit&&!view.timeline.length&&!activityUnavailable&&<div className="axis-detail-empty">No audit events were returned.</div>}
            {!!view.timeline.length&&<ol className="axis-detail-timeline" aria-label="Recorded audit events">{view.timeline.map(event=><li key={event.key}>
              <span className="axis-detail-event-mark"><Icon name="history" size={15}/></span><div><strong>{event.title}</strong><p>{event.actor||'Actor not recorded'}{event.timestamp&&<> · <time dateTime={event.timestamp}>{formatDetail(event.timestamp)}</time></>}</p>{event.sequence!==null&&<small>Event #{event.sequence}</small>}{event.evidence&&<details><summary>Verification reference</summary><code>{event.evidence}</code></details>}</div>
            </li>)}</ol>}
            {!!view.recordedDates.length&&<section className="axis-detail-date-section"><h3>Recorded dates</h3><p>These are record timestamps, not independent audit events.</p><dl className="axis-detail-fields">{view.recordedDates.map(date=><div className="axis-detail-field" key={date.key}><dt>{date.title}</dt><dd><time dateTime={date.timestamp}>{formatDetail(date.timestamp)}</time></dd></div>)}</dl></section>}
          </>}
        </section>)}</>}
      </div>
      {!loading&&!error&&actions&&<footer className="axis-detail-footer"><div><span>Available actions</span><p>Only actions permitted for your role.</p></div><div className="axis-detail-footer-actions">{actions}</div></footer>}
    </aside>
  </>
}

function DetailCollection({title,value}:{title:string;value:unknown}){
 const values=Array.isArray(value)?value:isRecord(value)?[value]:[]
 const rows=values.filter(isRecord)
 const primitives=values.filter(item=>!isRecord(item)&&!Array.isArray(item))
 // Retain the existing authorized record projection; never expand unbounded nested metadata.
 const columns=Array.from(new Set(rows.flatMap(row=>Object.keys(row)))).filter(visibleDetailKey).slice(0,6)
 return <details open className="axis-detail-collection">
  <summary><span><Icon name="layers" size={16}/>{title}</span><small>{values.length} {values.length===1?'record':'records'}</small><Icon name="expand_more" size={16}/></summary>
  {!values.length&&<p className="axis-detail-empty">No related records returned.</p>}
  {!!rows.length&&!!columns.length&&<div className="axis-detail-related-scroll" tabIndex={0} aria-label={title+' table'}><table><thead><tr>{columns.map(column=><th scope="col" key={column}>{humaniseDetail(column)}</th>)}</tr></thead><tbody>{rows.map((row,index)=><tr key={String(row.id||'')+'-'+index}>{columns.map(column=><td key={column}>{formatDetail(row[column],column)}</td>)}</tr>)}</tbody></table></div>}
  {!!primitives.length&&<ul className="axis-detail-value-list">{primitives.map((entry,index)=><li key={index}>{formatDetail(entry)}</li>)}</ul>}
 </details>
}
