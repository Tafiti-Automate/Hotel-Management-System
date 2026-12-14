import {useEffect,useRef,useState,type CSSProperties} from 'react'
import {Icon} from '../components/Icon'
import RecordDetailDrawer from '../components/RecordDetailDrawer'
import {errorMessage,readBackendPayload,getSessionGeneration} from '../lib/api'
import {workspaceScope} from '../features/shared/registerContinuity'
import {parseAuditPage} from '../features/shared/virtualRange'
import type {Row} from '../lib/data'
import {useApp} from '../state/AppContext'

export default function AuditLog(){
 const app=useApp()
 if(!app.user.isStaff&&!app.user.isSuperuser)return <div style={notice}>You do not have authority to view the audit log.</div>
 return <AuditRegister key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,app.route)}/>
}
function AuditRegister(){
 const [rows,setRows]=useState<Row[]>([]),[error,setError]=useState(''),[loading,setLoading]=useState(true)
 const [search,setSearch]=useState(''),[query,setQuery]=useState(''),[page,setPage]=useState(1),[revision,setRevision]=useState(0)
 const [count,setCount]=useState<number|null>(null),[hasNext,setHasNext]=useState(false),[hasPrevious,setHasPrevious]=useState(false)
 const [selectedRow,setSelectedRow]=useState<Row|null>(null)
 const [composing,setComposing]=useState(false)
 const sequence=useRef(0)
 useEffect(()=>{
  if(composing||search===query)return
  const timer=window.setTimeout(()=>{setQuery(search);setPage(1)},250)
  return ()=>window.clearTimeout(timer)
 },[search,query,composing])
 useEffect(()=>{
  const id=++sequence.current
  setLoading(true);setError('');setRows([]);setCount(null);setHasNext(false);setHasPrevious(false);setSelectedRow(null)
  const params=new URLSearchParams({ordering:'-created_at,-id',page:String(page)})
  if(query.trim())params.set('search',query.trim())
  void readBackendPayload<unknown>('audit-logs?'+params.toString()).then(result=>{
   const value=parseAuditPage<Row>(result)
   if(id!==sequence.current)return
   setRows(value.results);setCount(value.count);setHasNext(value.hasNext);setHasPrevious(value.hasPrevious)
  }).catch(reason=>{if(id===sequence.current)setError(errorMessage(reason))}).finally(()=>{if(id===sequence.current)setLoading(false)})
  return ()=>{sequence.current++}
 },[page,query,revision])
 const pending=loading||search!==query
 return <div className="enterprise-workspace audit-log-screen" style={{maxWidth:1400,margin:'0 auto'}}>
  <div style={{display:'flex',alignItems:'flex-end',gap:12,marginBottom:15}}><div><h1 style={{margin:0,fontSize:23}}>Audit log</h1><p style={{margin:'4px 0 0',color:'var(--text-muted)',fontSize:12.5}}>Recorded approvals, stock movements and controlled document deletions.</p></div><button onClick={()=>{setPage(1);setRevision(n=>n+1)}} disabled={loading} style={{...button,marginLeft:'auto'}}><Icon name="refresh" size={17}/>Refresh</button></div>
  <div className="axis-audit-query" style={{...panel,padding:10}}><input aria-label="Search audit events" value={search} onChange={e=>setSearch(e.target.value)} onCompositionStart={()=>setComposing(true)} onCompositionEnd={()=>setComposing(false)} onKeyDown={e=>{if(e.key==='Enter'&&!e.nativeEvent.isComposing&&!composing){setQuery(search);setPage(1)}}} placeholder="Search actions, documents or IDs" style={input}/><span role="status">{pending?'Searching…':count===null?'':count.toLocaleString()+' matching events'}</span></div>
  <div style={{...panel,overflow:'hidden',borderRadius:'0 0 8px 8px'}} aria-busy={pending}>
   {error&&<div role="alert" style={{padding:20,color:'var(--bad)'}}>{error} <button type="button" onClick={()=>{setPage(1);setRevision(n=>n+1)}} style={button}>Return to first page and retry</button></div>}
   {pending&&<div className="axis-document-skeleton" role="status" aria-label="Loading audit events" style={{padding:16}}>{Array.from({length:6},(_,i)=><span key={i}/>)}</div>}
   {!pending&&!error&&rows.map(row=><button type="button" onClick={()=>setSelectedRow(row)} className="procurement-record-row" key={String(row.id)} style={{...auditRow,width:'100%',border:0,borderBottom:'1px solid var(--border)',background:'var(--surface)',textAlign:'left',cursor:'pointer',font:'inherit'}}><span style={{fontWeight:600,color:'var(--text)'}}>{String(row.action).replace(/_/g,' ')}</span><span>{String(row.entity_type)}</span><span style={{fontFamily:"'JetBrains Mono',monospace",fontSize:12}}>{String(row.entity_id||'—').slice(0,12)}</span><span>{new Date(String(row.created_at)).toLocaleString()}</span><Icon name="chevron_right" size={18} color="var(--text-faint)"/></button>)}
   {!pending&&!error&&!rows.length&&<div style={notice}>No audit events match this view.</div>}
   <footer className="axis-audit-pager"><span>Page {page}{count!==null?' · '+count.toLocaleString()+' events':''}</span><div style={{display:'flex',gap:8}}><button style={button} disabled={pending||!hasPrevious} onClick={()=>setPage(p=>Math.max(1,p-1))}>Previous</button><button style={button} disabled={pending||!hasNext} onClick={()=>setPage(p=>p+1)}>Next</button></div></footer>
  </div>
  {selectedRow&&!pending&&<RecordDetailDrawer title="Audit event" subtitle={String(selectedRow.action||'Action').replace(/_/g,' ')+' · '+String(selectedRow.entity_type||'Record')} record={selectedRow} onClose={()=>setSelectedRow(null)}/>}
 </div>
}
const panel:CSSProperties={background:'var(--surface)',border:'1px solid var(--border)',boxShadow:'var(--shadow-sm)'}
const input:CSSProperties={width:340,maxWidth:'100%',height:36,border:'1px solid var(--border)',borderRadius:6,padding:'0 10px',font:'inherit',fontSize:12}
const button:CSSProperties={height:36,display:'flex',alignItems:'center',gap:6,border:'1px solid var(--border)',borderRadius:6,background:'var(--surface)',color:'var(--text-muted)',cursor:'pointer',padding:'0 12px',font:'inherit'}
const auditRow:CSSProperties={display:'grid',gridTemplateColumns:'1.2fr 1.5fr 1fr 1.2fr 20px',alignItems:'center',gap:12,padding:'12px 16px',borderBottom:'1px solid var(--border)',color:'var(--text-muted)',fontSize:12}
const notice:CSSProperties={padding:44,textAlign:'center',color:'var(--text-faint)',fontSize:12.5}
