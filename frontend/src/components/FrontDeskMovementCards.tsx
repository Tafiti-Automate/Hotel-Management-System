import {useMemo,useState} from 'react'
import {ArrowUpRight,Search} from 'lucide-react'
import RecordDetailDrawer from './RecordDetailDrawer'
import type {Row} from '../lib/data'
import {folioBalance,guestLabel,reservationsForView,roomTypeLabel,stayNights,type FolioBalance,type ReservationView} from '../features/shared/frontOfficeExperience'
const text=(value:unknown)=>String(value??'').trim()
const movementViews=[['arrivals','Arrivals'],['departures','Departures'],['inhouse','In house'],['upcoming','Upcoming'],['missed','Missed']] as const
export default function FrontDeskMovementCards({rooms,types,reservations,guests,folios,balances,date,ready,onReview,onFolio,view,onView}:{rooms:Row[];types:Row[];reservations:Row[];guests:Row[];folios:Row[];balances:FolioBalance[];date:string;ready:boolean;onReview?:(row:Row)=>void;onFolio?:(folio:Row)=>void;view:ReservationView|'property';onView:(v:ReservationView|'property')=>void}){
 const [query,setQuery]=useState(''),[page,setPage]=useState(1),[selected,setSelected]=useState('')
 const roomIndex=useMemo(()=>new Map(rooms.map(r=>[text(r.id),r])),[rooms])
 const guestIndex=useMemo(()=>new Map(guests.map(r=>[text(r.id),r])),[guests])
 const folioIndex=useMemo(()=>new Map(folios.map(r=>[text(r.reservation),r])),[folios])
 const rows=view==='property'?[]:reservationsForView(reservations,view,date).filter(r=>[r.reference,roomIndex.get(text(r.room))?.number,guestLabel(guestIndex.get(text(r.customer)))].some(v=>text(v).toLowerCase().includes(query.trim().toLowerCase())))
 const totalPages=Math.max(1,Math.ceil(rows.length/24)),currentPage=Math.min(page,totalPages)
 const select=(v:ReservationView|'property')=>{onView(v);setQuery('');setPage(1);setSelected('')}
 const detail=ready?rows.find(r=>text(r.id)===selected):undefined
 const detailRoom=roomIndex.get(text(detail?.room)),detailFolio=folioIndex.get(text(detail?.id))
 return <section className="axis-movement-panel" aria-label="Guest movements">
  <div className="axis-movement-tabs" role="group" aria-label="Guest movement cards">
   <button type="button" aria-pressed={view==='property'} onClick={()=>select('property')}>Property map <span>{ready?rooms.length:'—'}</span></button>
   {movementViews.map(([id,label])=><button type="button" key={id} aria-pressed={view===id} onClick={()=>select(id)}>{label} <span>{ready?reservationsForView(reservations,id,date).length:'—'}</span></button>)}
  </div>
  {view!=='property'&&<div className="axis-movement-body">
   <label className="axis-movement-search"><Search size={17}/><input type="search" aria-label="Search guest movement cards" placeholder="Search guest, room or reference" value={query} onChange={e=>{setQuery(e.target.value);setPage(1)}}/></label>
   {!ready?<div role="status" className="hs-empty">Waiting for verified reservation records…</div>:!rows.length?<div className="hs-empty">No guest movements match this view.</div>:<div className="axis-movement-grid">
    {rows.slice((currentPage-1)*24,currentPage*24).map(r=>{
      const room=roomIndex.get(text(r.room)),guest=guestLabel(guestIndex.get(text(r.customer))),balance=folioBalance(folioIndex.get(text(r.id)),balances)
      return <button key={text(r.id)} className="axis-sage-card axis-guest-card" type="button" aria-label={'Review reservation '+text(r.reference)+' for '+guest} onClick={()=>setSelected(text(r.id))}>
       <span className="axis-sage-top"><span className="axis-sage-number"><small>Room</small><strong>{text(room?.number)||'—'}</strong></span><span className="axis-sage-inset"><strong>{guest}</strong><small>{roomTypeLabel(room,types)}</small><span className="axis-sage-badge" data-status={text(r.status)}>{r.status==='checked_in'?'In house':r.status==='reserved'?(view==='missed'?'Missed arrival':'Reserved'):text(r.status).replaceAll('_',' ')}</span></span><ArrowUpRight size={15} className="axis-sage-arrow" aria-hidden="true"/></span>
       <span className="axis-sage-footer"><span><small>Nights</small><strong>{stayNights(r)??'—'}</strong></span><span><small>Posted balance</small><strong data-tone={balance.tone}>{balance.label}</strong></span></span>
      </button>
    })}
   </div>}
   {ready&&rows.length>24&&<div className="axis-audit-pager"><span>{rows.length} bookings · Page {currentPage} of {totalPages}</span><div className="hs-inline-actions"><button className="hs-button" disabled={currentPage===1} onClick={()=>setPage(currentPage-1)}>Previous</button><button className="hs-button" disabled={currentPage===totalPages} onClick={()=>setPage(currentPage+1)}>Next</button></div></div>}
  </div>}
  {detail&&<RecordDetailDrawer title="Guest movement details" subtitle={guestLabel(guestIndex.get(text(detail.customer)))} record={{reference:detail.reference,room:text(detailRoom?.number)||'Unassigned',room_type:roomTypeLabel(detailRoom,types),arrival:detail.arrival_date,departure:detail.departure_date,nights:stayNights(detail),status:detail.status,posted_balance:folioBalance(detailFolio,balances).label}} actions={<div className="axis-fo-drawer-actions">{onReview&&<button type="button" className="hs-button hs-button-primary" onClick={()=>{setSelected('');onReview(detail)}}>Open reservation</button>}{detailFolio&&onFolio&&<button type="button" className="hs-button" onClick={()=>{setSelected('');onFolio(detailFolio)}}>View guest folio</button>}</div>} onClose={()=>setSelected('')}/>}
 </section>
}
