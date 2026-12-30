import {Fragment,useMemo,useState,type CSSProperties} from 'react'
import {ChevronLeft,ChevronRight,ChevronsLeft,ChevronsRight,ChevronDown} from 'lucide-react'
import type {Row} from '../lib/data'
import {guestLabel,roomState,roomStateLabel,roomTypeLabel,folioBalance,stayNights,type FolioBalance} from '../features/shared/frontOfficeExperience'
import {activeCalendarReservation,buildReservationCalendar,calendarDates,calendarIntersects,shiftCalendarDate,validCalendarDate,monthDates,shiftPlanningMonth,groupCalendarRooms,scheduledCounts,fixedRateLabel,type CalendarSpan,type CalendarSegment,type CalendarMode,type CalendarRate} from '../features/shared/frontOfficeCalendar'
import RecordDetailDrawer from './RecordDetailDrawer'

const text=(value:unknown)=>String(value??'').trim()
const heading=new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',timeZone:'UTC'})
const weekday=new Intl.DateTimeFormat('en-GB',{weekday:'short',timeZone:'UTC'})
const monthFormat=new Intl.DateTimeFormat('en-GB',{month:'long',year:'numeric',timeZone:'UTC'})
const format=(date:string,formatter=heading)=>formatter.format(new Date(date+'T00:00:00Z'))
const stateLabel=(s:CalendarSegment)=>s.state==='checked_in'?'In house':s.state==='reserved'?'Reserved':s.state==='conflict'?'Conflict':s.state==='review'?'Needs review':'Unavailable'
type Props={
 rooms:Row[];types:Row[];reservations:Row[];guests:Row[];ready:boolean;refreshing:boolean;today:string
 mode?:CalendarMode;rates?:CalendarRate[];folios?:Row[];balances?:FolioBalance[]
 onReview?:(reservation:Row)=>void;onBook?:(room:Row,arrival:string,departure:string)=>void;onFolio?:(folio:Row)=>void
}

export default function ReservationCalendar({rooms,types,reservations,guests,ready,refreshing,today,mode='calendar',rates=[],folios=[],balances=[],onReview,onBook,onFolio}:Props){
 const [start,setStart]=useState(today),[month,setMonth]=useState(today.slice(0,7)+'-01'),[span,setSpan]=useState<CalendarSpan>(14)
 const [floor,setFloor]=useState(''),[type,setType]=useState(''),[query,setQuery]=useState(''),[page,setPage]=useState(1)
 const [collapsed,setCollapsed]=useState<string[]>([]),[selected,setSelected]=useState('')
 const dates=useMemo(()=>mode==='planner'?monthDates(month):calendarDates(start,span),[mode,month,start,span])
 const floors=useMemo(()=>[...new Set(rooms.map(room=>text(room.floor)||'Unspecified'))].sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})),[rooms])
 const typesById=useMemo(()=>new Map(types.map(row=>[text(row.id),row])),[types])
 const guestsById=useMemo(()=>new Map(guests.map(row=>[text(row.id),row])),[guests])
 const roomIds=useMemo(()=>new Set(rooms.map(room=>text(room.id))),[rooms])
 const matchedRoomIds=useMemo(()=>{
  const term=query.trim().toLowerCase()
  return new Set(reservations.filter(row=>calendarIntersects(row,dates)&&[row.reference,guestLabel(guestsById.get(text(row.customer)))].some(v=>text(v).toLowerCase().includes(term))).map(r=>text(r.room)))
 },[reservations,dates,query,guestsById])
 const filteredRooms=useMemo(()=>rooms.filter(room=>(!floor||(text(room.floor)||'Unspecified')===floor)&&(!type||text(room.room_type)===type)&&(!query.trim()||text(room.number).toLowerCase().includes(query.trim().toLowerCase())||matchedRoomIds.has(text(room.id)))).sort((a,b)=>roomTypeLabel(a,types).localeCompare(roomTypeLabel(b,types))||text(a.number).localeCompare(text(b.number),undefined,{numeric:true})),[rooms,types,floor,type,query,matchedRoomIds])
 const allRows=useMemo(()=>buildReservationCalendar(filteredRooms,reservations,dates,today),[filteredRooms,reservations,dates,today])
 const groups=useMemo(()=>groupCalendarRooms(allRows,types),[allRows,types])
 const visibleRows=allRows.filter(r=>!collapsed.includes(text(r.room.room_type)||'unclassified'))
 const pageSize=40,totalPages=Math.max(1,Math.ceil(visibleRows.length/pageSize)),currentPage=Math.min(page,totalPages)
 const visibleIds=new Set(visibleRows.slice((currentPage-1)*pageSize,currentPage*pageSize).map(r=>text(r.room.id)))
 const unassigned=reservations.filter(row=>activeCalendarReservation(row)&&!roomIds.has(text(row.room))&&calendarIntersects(row,dates))
 const navigationDisabled=refreshing||!ready
 const gridStyle={'--axis-calendar-days':dates.length} as CSSProperties
 const selectedRow=ready&&!refreshing?reservations.find(r=>text(r.id)===selected):undefined
 const selectedRoom=rooms.find(r=>text(r.id)===text(selectedRow?.room))
 const selectedFolio=folios.find(f=>text(f.reservation)===text(selectedRow?.id))
 const counts=scheduledCounts(allRows,dates.length)
 const navigate=(direction:number,fast=false)=>{
  if(mode==='planner')setMonth(shiftPlanningMonth(month,direction*(fast?12:1)))
  else setStart(shiftCalendarDate(start,direction*(fast?span:1)))
 }
 const selectedDate=mode==='planner'?month:start
 const backDisabled=navigationDisabled||selectedDate<'0002-02-01',nextDisabled=navigationDisabled||selectedDate>'9998-10-01'
 const reset=()=>{setStart(today);setMonth(today.slice(0,7)+'-01')}
 const bookingTitle=(segment:CalendarSegment)=>{
  const r=segment.reservation!
  return stateLabel(segment)+' · '+guestLabel(guestsById.get(text(r.customer)))+' · '+text(r.reference)+' · '+text(r.arrival_date)+' to '+text(r.departure_date)
 }
 const title=mode==='planner'?'Monthly planner':mode==='timeline'?'Stay timeline':'Reservation calendar'
 return <section className="hs-panel axis-reservation-calendar axis-planning-calendar" data-calendar-mode={mode} aria-label={title}>
  <div className="hs-panel-head"><h2>{title}</h2><span role="status">{refreshing?'Refreshing records…':ready?'Scheduled room nights':'Records not verified'}</span></div>
  <div className="hs-panel-body">
   <div className="axis-cal-toolbar">
    <div className="axis-cal-period">
     <button type="button" className="hs-button" disabled={backDisabled} aria-label="Previous calendar period" onClick={()=>navigate(-1,true)}><ChevronsLeft size={17}/></button>
     <button type="button" className="hs-button" disabled={backDisabled} aria-label="Previous calendar day or month" onClick={()=>navigate(-1)}><ChevronLeft size={17}/></button>
     <button type="button" className="hs-button axis-cal-today" disabled={navigationDisabled} onClick={reset}>Today</button>
     <button type="button" className="hs-button" disabled={nextDisabled} aria-label="Next calendar day or month" onClick={()=>navigate(1)}><ChevronRight size={17}/></button>
     <button type="button" className="hs-button" disabled={nextDisabled} aria-label="Next calendar period" onClick={()=>navigate(1,true)}><ChevronsRight size={17}/></button>
     <strong>{mode==='planner'?format(month,monthFormat):format(dates[0])+' – '+format(dates[dates.length-1])+' '+dates[dates.length-1].slice(0,4)}</strong>
    </div>
    {mode!=='planner'&&<div className="axis-cal-spans" role="group" aria-label="Calendar period length">{([7,14,30] as const).map(value=><button className={'hs-button '+(span===value?'hs-button-primary':'')} type="button" key={value} aria-pressed={span===value} disabled={navigationDisabled} onClick={()=>setSpan(value)}>{value} days</button>)}</div>}
   </div>
   <div className="axis-cal-filters">
    {mode==='planner'?<label>Planning month<input type="month" value={month.slice(0,7)} min="0002-01" max="9998-12" disabled={navigationDisabled} onChange={e=>{const d=e.target.value+'-01';if(validCalendarDate(d)&&d>='0002-01-01'&&d<='9998-12-01')setMonth(d)}}/></label>:<label>Start date<input type="date" value={start} min="0002-01-01" max="9998-12-01" disabled={navigationDisabled} onChange={e=>{if(validCalendarDate(e.target.value)&&e.target.value>='0002-01-01'&&e.target.value<='9998-12-01')setStart(e.target.value)}}/></label>}
    <label>Find room or guest<input type="search" value={query} placeholder="Room, guest or reference" disabled={navigationDisabled} onChange={e=>{setQuery(e.target.value);setPage(1)}}/></label>
    <label>Floor<select value={floor} disabled={navigationDisabled} onChange={e=>{setFloor(e.target.value);setPage(1)}}><option value="">All floors</option>{floors.map(value=><option key={value}>{value}</option>)}</select></label>
    <label>Room type<select value={type} disabled={navigationDisabled} onChange={e=>{setType(e.target.value);setPage(1);setCollapsed([])}}><option value="">All room types</option>{[...typesById.entries()].map(([id,row])=><option key={id} value={id}>{text(row.name)}</option>)}</select></label>
   </div>
   {ready&&!refreshing?<Fragment>
    <div className="axis-cal-legend" aria-label="Calendar legend"><span data-state="checked_in">In house</span><span data-state="reserved">Reserved</span><span data-state="blocked">Unavailable</span><span data-state="review">Needs review</span><span data-state="conflict">Conflict</span><span data-state="clear">No recorded booking</span></div>
    {!!unassigned.length&&<div className="hs-notice hs-notice-info" role="status">{unassigned.length} active {unassigned.length===1?'reservation is':'reservations are'} not linked to a property room in this period. Review the reservation register before allocating rooms.</div>}
    {groups.length?<div className="axis-cal-scroll" role="region" aria-label="Scrollable room reservation schedule" tabIndex={0}>
     <div className="axis-cal-grid" style={gridStyle} role="table" aria-label="Scheduled reservation nights by room">
      <div className="axis-cal-row axis-cal-month-row" role="row"><div className="axis-cal-room" role="cell">ROOM INVENTORY</div>{dates.map((d,i)=>i===0||d.slice(0,7)!==dates[i-1].slice(0,7)?<div key={d} role="cell" className="axis-cal-month-label" style={{gridColumn:'span '+dates.filter(day=>day.slice(0,7)===d.slice(0,7)).length}}>{format(d,monthFormat)}</div>:null)}</div>
      <div className="axis-cal-row axis-cal-header" role="row"><div className="axis-cal-room" role="columnheader"><strong>Room</strong><small>Scheduled / total</small></div>{dates.map((d,i)=><div key={d} role="columnheader" data-today={d===today} data-weekend={['Sat','Sun'].includes(format(d,weekday))} className="axis-cal-date"><small>{format(d,weekday)}</small><strong>{d.slice(8)}</strong><span title="Scheduled booked rooms / filtered rooms">{counts[i].booked}/{allRows.length}</span></div>)}</div>
      {groups.map(group=>{
       const groupCounts=scheduledCounts(group.rooms,dates.length),isCollapsed=collapsed.includes(group.id)
       return <Fragment key={group.id}>
        <div className="axis-cal-row axis-cal-group" role="row"><div className="axis-cal-room" role="rowheader"><button type="button" className="axis-cal-group-toggle" aria-expanded={!isCollapsed} onClick={()=>{setCollapsed(old=>old.includes(group.id)?old.filter(x=>x!==group.id):[...old,group.id]);setPage(1)}}><ChevronDown size={15} data-collapsed={isCollapsed}/><strong>{group.name}</strong><small>{group.rooms.length}</small></button></div>{dates.map((d,i)=><div role="cell" key={d} className="axis-cal-group-day" data-today={d===today}><strong title="Rooms with no recorded booking; not confirmed available">{groupCounts[i].clear}</strong>{mode!=='planner'&&<small title="Approved fixed rate indication; verify full stay">{fixedRateLabel(rates,group.id,d)||'—'}</small>}</div>)}</div>
        {!isCollapsed&&group.rooms.filter(row=>visibleIds.has(text(row.room.id))).map(({room,segments})=><div className="axis-cal-row" role="row" key={text(room.id)}>
         <div className="axis-cal-room" role="rowheader"><strong><i data-room-state={roomState(room)}/>{text(room.number)}</strong><small>{roomStateLabel[roomState(room)]}</small></div>
         {segments.map(segment=>{
          const d=dates[segment.start],name=segment.reservation?guestLabel(guestsById.get(text(segment.reservation.customer))):'',desc=segment.reservation?bookingTitle(segment):segment.reason||'No recorded booking'
          const bookable=segment.state==='clear'&&d>=today&&!!onBook&&validCalendarDate(d)
          return <div className="axis-cal-cell" role="cell" aria-colspan={segment.length} key={segment.start} style={{gridColumn:'span '+segment.length}} data-state={segment.state} data-today={dates.slice(segment.start,segment.start+segment.length).includes(today)} data-weekend={segment.length===1&&['Sat','Sun'].includes(format(d,weekday))}>
           {segment.state==='clear'?bookable?<button type="button" className="axis-cal-empty-button" title="Start a draft; verify availability before saving" aria-label={'Start reservation draft for room '+text(room.number)+' on '+d} onClick={()=>onBook?.(room,d,shiftCalendarDate(d,1))}>+</button>:<span className="axis-cal-empty-mark" aria-label="No recorded booking">–</span>:segment.reservation?<button type="button" className="axis-cal-bar" title={desc} aria-label={desc} onClick={()=>setSelected(text(segment.reservation?.id))}><strong>{name}</strong>{mode!=='planner'&&<small>{stateLabel(segment)} · {text(segment.reservation.reference)}</small>}</button>:<div className="axis-cal-bar" title={desc}><strong>{stateLabel(segment)}</strong>{mode!=='planner'&&<small>{segment.reason}</small>}</div>}
          </div>
         })}
        </div>)}
       </Fragment>
      })}
     </div>
    </div>:<div className="hs-empty">No property rooms match these filters.</div>}
    <div className="axis-audit-pager"><span>{filteredRooms.length} rooms · Page {currentPage} of {totalPages}</span><div className="hs-inline-actions"><button className="hs-button" type="button" disabled={currentPage<=1} onClick={()=>setPage(currentPage-1)}>Previous rooms</button><button className="hs-button" type="button" disabled={currentPage>=totalPages} onClick={()=>setPage(currentPage+1)}>Next rooms</button></div></div>
   </Fragment>:<div className="hs-empty" role="status">{refreshing?'Loading the property schedule…':'The complete room and reservation records could not be verified. Refresh to view the calendar.'}</div>}
   <p className="axis-cal-note">Group numbers show rooms with no recorded booking, not confirmed availability. Fixed rates are indicative, where authorized; verify the full stay before saving. Scheduled nights exclude departure dates and do not reconstruct historical occupancy.</p>
  </div>
  {selectedRow&&<RecordDetailDrawer title="Stay details" subtitle={guestLabel(guestsById.get(text(selectedRow.customer)))} record={{reference:selectedRow.reference,room:text(selectedRoom?.number)||'Unassigned',room_type:roomTypeLabel(selectedRoom,types),arrival:selectedRow.arrival_date,departure:selectedRow.departure_date,nights:stayNights(selectedRow),status:selectedRow.status,posted_balance:folioBalance(selectedFolio,balances).label}} actions={<div className="axis-fo-drawer-actions">{onReview&&<button className="hs-button hs-button-primary" onClick={()=>{setSelected('');onReview(selectedRow)}}>Open reservation</button>}{selectedFolio&&onFolio&&<button className="hs-button" onClick={()=>{setSelected('');onFolio(selectedFolio)}}>View guest folio</button>}</div>} onClose={()=>setSelected('')}/>}
 </section>
}
