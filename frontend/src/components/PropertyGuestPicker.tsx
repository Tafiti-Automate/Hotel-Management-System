import {useEffect,useId,useState} from 'react'
import type {Row} from '../lib/data'
import {errorMessage,readBackendPayload} from '../lib/api'

const text=(value:unknown)=>String(value??'').trim()
type Directory={results:Row[];count:number;page:number;pages:number}
type Props={label:string;value:string;onChange:(id:string)=>void;selected?:Row|null;disabled?:boolean;required?:boolean;className?:string}

// Use the property-scoped, server-paginated directory, never the capped
// legacy shortlist. Retain the selected record through search and paging.
export default function PropertyGuestPicker({label,value,onChange,selected,disabled=false,required=true,className}:Props){
 const id=useId()
 const [draft,setDraft]=useState('')
 const [query,setQuery]=useState('')
 const [page,setPage]=useState(1)
 const [revision,setRevision]=useState(0)
 const [directory,setDirectory]=useState<Directory>({results:[],count:0,page:1,pages:1})
 const [cached,setCached]=useState<Row|null>(null)
 const [loading,setLoading]=useState(true)
 const [error,setError]=useState('')
 const [selectionError,setSelectionError]=useState('')
 useEffect(()=>{
  let active=true
  setLoading(true);setError('')
  readBackendPayload<Directory>('hospitality-guest-lifecycle?q='+encodeURIComponent(query)+'&page='+page)
   .then(result=>{if(active){if(!Array.isArray(result.results))throw new Error('Guest directory response is unavailable.');setDirectory(result)}})
   .catch(reason=>{if(active){setDirectory({results:[],count:0,page:1,pages:1});setError(errorMessage(reason))}})
   .finally(()=>{if(active)setLoading(false)})
  return()=>{active=false}
 },[query,page,revision])
 const inPage=directory.results.find(row=>text(row.id)===value)
 const chosen=[selected,cached,inPage].find(row=>row&&text(row.id)===value)
 useEffect(()=>{
  setSelectionError('')
  if(!value||chosen)return
  let active=true
  readBackendPayload<Row>('hospitality-guests/'+encodeURIComponent(value))
   .then(row=>{if(active&&text(row.id)===value&&text(row.name))setCached(row)})
   .catch(reason=>{if(active)setSelectionError(errorMessage(reason))})
  return()=>{active=false}
 },[value,Boolean(chosen),revision])
 const choices=chosen&&!inPage?[chosen,...directory.results]:directory.results
 const search=()=>{setQuery(draft.trim());setPage(1);setRevision(n=>n+1)}
 return <div className={className} style={{display:'grid',gap:8,minWidth:0}}>
  <label htmlFor={id+'-query'}>Find guest by name, phone or email</label>
  <div style={{display:'flex',gap:8,flexWrap:'wrap'}}>
   <input id={id+'-query'} type="search" value={draft} maxLength={200} disabled={disabled} placeholder="Search registered guests" style={{flex:'1 1 160px',minWidth:0}} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();search()}}}/>
   <button className="hs-button" type="button" disabled={disabled||loading} onClick={search}>Search</button>
  </div>
  <label htmlFor={id}>{label}</label>
  <select id={id} value={value} required={required} disabled={disabled} onChange={e=>{const row=choices.find(g=>text(g.id)===e.target.value);setCached(row||null);onChange(e.target.value)}}>
   <option value="">Select registered guest</option>
   {choices.map(row=><option key={text(row.id)} value={text(row.id)}>{text(row.name)}{row.phone?' · '+text(row.phone):''}</option>)}
  </select>
  <div aria-live="polite" style={{display:'flex',gap:8,alignItems:'center',flexWrap:'wrap'}}>
   {loading?<small>Loading guest directory…</small>:error?<small role="alert">{error}</small>:<small>{directory.count} registered guest{directory.count===1?'':'s'}{query?' matching search':''} · Page {directory.page} of {directory.pages}</small>}
   {directory.pages>1&&!error&&<><button type="button" className="hs-button" disabled={disabled||loading||directory.page<=1} onClick={()=>setPage(directory.page-1)}>Previous guests</button><button type="button" className="hs-button" disabled={disabled||loading||directory.page>=directory.pages} onClick={()=>setPage(directory.page+1)}>Next guests</button></>}
   {(error||selectionError)&&<button type="button" className="hs-button" disabled={disabled||loading} onClick={()=>setRevision(n=>n+1)}>Retry guest lookup</button>}
  </div>
  {selectionError&&<small role="alert">Selected guest could not be verified. {selectionError}</small>}
 </div>
}
