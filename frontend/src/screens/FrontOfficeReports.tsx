import {useCallback,useEffect,useRef,useState} from 'react'
import {captureSessionGuard,readBackendPayload,createBackendRecord,errorMessage} from '../lib/api'
import {useApp} from '../state/AppContext'
import {Icon} from '../components/Icon'
import { RowAction } from '../components/RowAction'
import OverviewAnalytics from '../components/OverviewAnalytics'
import {readBackendRecords} from '../lib/api'
type Guest={id:string;customer_id:string;room:string|null;room_type:string|null;guest:string;company:string;arrival:string;departure:string;adults:number;children:number;pax:number;reference:string;nationality:string|null}
type Rate=Guest&{plan:string|null;agreed:string|null;charged:string|null;net:string|null;tax:string|null;variance:string|null;journal_status:string|null;result:string}
type Report={property:string;as_of:string;rate_date:string;night_audit_closed:boolean;guests:Guest[];rates:Rate[];nationalities:{nationality:string;lead_stays:number}[];totals:{stays:number;rooms:number;pax:number;nationality_missing:number}}
const tabs=[['guests','In-house guests by room'],['rates','In-house rate check'],['nationalities','Nationalities'],['analytics','Reservation analytics']] as const
type Tab=typeof tabs[number][0]
const cash=(v:string|null)=>v==null?'—':Number(v).toLocaleString('en-UG',{maximumFractionDigits:2})
const text=(v:unknown)=>v==null||v===''?'—':String(v)
export default function FrontOfficeReports(){
 const app=useApp(),canEdit=app.user.permissions.includes('hospitality.change_propertyguest')
 const [tab,setTab]=useState<Tab>('guests'),[date,setDate]=useState(''),[data,setData]=useState<Report|null>(null)
 const [history,setHistory]=useState<import('../lib/data').Row[]|null>(null),[historyError,setHistoryError]=useState(false)
 useEffect(()=>{if(tab!=='analytics')return;const current=captureSessionGuard();let active=true;setHistory(null);setHistoryError(false);readBackendRecords('hospitality-reservations').then(rows=>{if(current()&&active)setHistory(rows.filter(r=>String(r.branch)===app.user.branchId))}).catch(()=>{if(current()&&active)setHistoryError(true)});return()=>{active=false}},[tab,app.user.branchId,app.user.id])
 const [loading,setLoading]=useState(true),[error,setError]=useState(''),[saving,setSaving]=useState(false),[search,setSearch]=useState('')
 const [editing,setEditing]=useState<Guest|null>(null),[nation,setNation]=useState(''),[reason,setReason]=useState('')
 const seq=useRef(0),lock=useRef(false)
 const load=useCallback(async()=>{
  const id=++seq.current,current=captureSessionGuard()
  setLoading(true);setError('');setData(null)
  try{const result=await readBackendPayload<Report>('hospitality-front-office-reports/'+(date?'?rate_date='+encodeURIComponent(date):''))
   if(!Array.isArray(result?.guests)||!Array.isArray(result?.rates)||!Array.isArray(result?.nationalities)||!result.totals)throw Error('Report data unavailable')
   if(current()&&id===seq.current)setData(result)
  }catch(e){if(current()&&id===seq.current)setError(errorMessage(e))}
  finally{if(current()&&id===seq.current)setLoading(false)}
 },[date])
 useEffect(()=>{void load();return()=>{seq.current++}},[load])
 const save=async()=>{
  if(!editing||!canEdit||lock.current||reason.trim().length<8)return
  lock.current=true;setSaving(true);setError('')
  const current=captureSessionGuard()
  try{await createBackendRecord('hospitality-guests/'+encodeURIComponent(editing.customer_id)+'/nationality',{nationality:nation.trim(),reason:reason.trim()});if(current()){setEditing(null);await load()}}
  catch(e){if(current())setError(errorMessage(e))}
  finally{lock.current=false;if(current())setSaving(false)}
 }
 const matches=(r:Guest)=>[r.room,r.guest,r.reference,r.nationality].some(x=>String(x??'').toLowerCase().includes(search.trim().toLowerCase()))
 const guests=data?.guests.filter(matches)??[],rates=data?.rates.filter(matches)??[]
 const csv=()=>{
  if(!data)return
  const columns=tab==='guests'?['room','guest','room_type','arrival','departure','adults','children','pax','reference','nationality']:tab==='rates'?['room','guest','reference','plan','agreed','charged','net','tax','variance','journal_status','result']:['nationality','lead_stays']
  const rows=tab==='guests'?guests:tab==='rates'?rates:data.nationalities
  const escape=(v:unknown)=>{let s=String(v??'');if(typeof v==='string'&&/^[\s]*[=+@-]/.test(s)&&! /^-?\d+(\.\d+)?$/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}
  const body=[columns.join(','),...rows.map(r=>columns.map(k=>escape((r as unknown as Record<string,unknown>)[k])).join(','))].join('\r\n')
  const url=URL.createObjectURL(new Blob([body],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='front-office-'+tab+'-'+data.rate_date+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
 }
 return <div className="hs-workspace"><header className="hs-heading"><div><span className="hs-eyebrow">Front Office / Reports</span><h1>Front Office Reports</h1><p>Current in-house stays · {data?.property??'Assigned property'}</p></div><button className="hs-button" onClick={()=>void load()} disabled={loading||saving}><Icon name="refresh" size={16}/> Refresh</button></header>
 {error&&<p className="hs-notice hs-notice-error" role="alert">{error}</p>}
 <div className="hs-stats">{[['In-house stays',data?.totals.stays],['Occupied room records',data?.totals.rooms],['Registered pax',data?.totals.pax],['Nationality missing',data?.totals.nationality_missing]].map(([label,value])=><div className="hs-metric" key={label}><span>{label}</span><strong>{value??'—'}</strong></div>)}</div>
 <div className="hs-inline-actions">{tabs.map(([key,label])=><button type="button" key={key} className={'hs-button '+(tab===key?'hs-button-primary':'')} aria-pressed={tab===key} onClick={()=>{setTab(key);setEditing(null);setSearch('')}}>{label}</button>)}</div>
 {tab==='analytics'?<>{historyError?<p className="hs-notice hs-notice-error">Reservation history unavailable.</p>:<OverviewAnalytics title="Reservations analytics" scope={app.user.branchId} ready={history!==null} dateLabel="Scheduled arrival date" groups={[{label:'Reservations',rows:(history??[]).map(r=>({...r,analytics_date:r.arrival_date}))}]}/>}</>:<section className="hs-panel"><div className="hs-panel-head"><h2>{tabs.find(x=>x[0]===tab)?.[1]}</h2><button className="hs-button" disabled={!data||loading} onClick={csv}>Export CSV</button></div>
 <div className="hs-panel-body hs-menu-controls">{tab!=='nationalities'&&<label>Search<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Room, guest, reference"/></label>}{tab==='rates'&&<label>Charge date<input type="date" value={date||data?.rate_date||''} onChange={e=>setDate(e.target.value)}/></label>}</div>
 {loading&&<p className="hs-empty" role="status">Loading report…</p>}
 {data&&<><p className="hs-panel-body">{tab==='rates'?'Current checked-in stays only. Selected date checks nightly charge evidence; draft/approved is not posted. Today may not yet be chargeable.':tab==='nationalities'?'Counts are lead-guest stays, not every occupant. Missing nationalities are not inferred.':'Current checked-in reservations, ordered by room number. Pax includes adults and children.'}</p>
 <div className="hs-table-wrap"><table className="hs-table">
 {tab==='guests'?<><thead><tr>{['Room','Lead guest','Room type','Arrival','Departure','Adults','Children','Pax','Reference','Nationality','Action'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{guests.map(r=><tr key={r.id}>{[r.room,r.guest,r.room_type,r.arrival,r.departure,r.adults,r.children,r.pax,r.reference,r.nationality].map((v,i)=><td key={i}>{text(v)}</td>)}<td>{canEdit&&<RowAction icon="edit" label={`Edit nationality for ${text(r.guest)}`} disabled={saving} onClick={()=>{setEditing(r);setNation(r.nationality??'');setReason('')}}/>}</td></tr>)}</tbody></>:tab==='rates'?<><thead><tr>{['Room','Lead guest','Rate plan','Agreed UGX','Charged UGX','Net','Tax','Variance','Posting','Check'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{rates.map(r=><tr key={r.id}>{[r.room,r.guest,r.plan,cash(r.agreed),cash(r.charged),cash(r.net),cash(r.tax),cash(r.variance),r.journal_status,r.result].map((v,i)=><td key={i}>{text(v)}</td>)}</tr>)}</tbody></>:<><thead><tr><th>Nationality</th><th>Lead-guest stays</th><th>Share</th></tr></thead><tbody>{data.nationalities.map(r=><tr key={r.nationality}><td>{r.nationality}</td><td>{r.lead_stays}</td><td>{data.totals.stays?(100*r.lead_stays/data.totals.stays).toFixed(1)+'%':'—'}</td></tr>)}</tbody></>}
 </table></div>{!(tab==='guests'?guests.length:tab==='rates'?rates.length:data.nationalities.length)&&<p className="hs-empty">No matching records.</p>}</>}
 {editing&&<form className="hs-panel-body hs-booking-form" onSubmit={e=>{e.preventDefault();void save()}}><h3>Nationality · {editing.guest}</h3><label>Declared nationality<input maxLength={100} value={nation} disabled={saving} onChange={e=>setNation(e.target.value)}/></label><label>Correction reason<input required minLength={8} maxLength={250} value={reason} disabled={saving} onChange={e=>setReason(e.target.value)}/></label><button className="hs-button hs-button-primary" disabled={saving||reason.trim().length<8}>Save nationality</button><button className="hs-button" type="button" disabled={saving} onClick={()=>setEditing(null)}>Cancel</button></form>}
 </section>}</div>
}
