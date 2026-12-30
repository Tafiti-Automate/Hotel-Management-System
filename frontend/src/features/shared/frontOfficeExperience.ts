import type {Row} from '../../lib/data'
const text=(v:unknown)=>String(v??'').trim()
export type RoomState='ready'|'vacant'|'occupied'|'out_of_order'|'inactive'|'unknown'
export function roomState(room:Row):RoomState{
 if(room.is_active===false)return 'inactive'
 if(room.is_active!==true)return 'unknown'
 if(room.status==='out_of_order')return 'out_of_order'
 if(room.status==='occupied')return 'occupied'
 if(room.status==='vacant')return ['clean','inspected'].includes(room.housekeeping_status)?'ready':'vacant'
 return 'unknown'
}
export const roomStateLabel:Record<RoomState,string>={ready:'Vacant · clean/inspected',vacant:'Vacant · condition review',occupied:'Occupied',out_of_order:'Out of order',inactive:'Inactive',unknown:'Unknown'}
export function availabilityKey(arrival:string,departure:string){
 return /^\d{4}-\d{2}-\d{2}$/.test(arrival)&&/^\d{4}-\d{2}-\d{2}$/.test(departure)&&departure>arrival?arrival+'|'+departure:''
}
export function reservationMatches(row:Row,filter:string,search:string,room:string,guest:string){
 const status=text(row.status)
 const match=filter==='all'||(filter==='active'?['reserved','checked_in'].includes(status):status===filter)
 return match&&[row.reference,status,room,guest].some(value=>text(value).toLowerCase().includes(search.trim().toLowerCase()))
}

export type ReservationView='arrivals'|'inhouse'|'departures'|'upcoming'|'missed'|'history'
export const reservationViews: readonly [ReservationView,string][]=[['arrivals','Arrivals today'],['inhouse','In-house'],['departures','Departures due'],['upcoming','Upcoming'],['missed','Missed arrivals'],['history','All history']]
export function reservationsForView(rows:Row[],view:ReservationView,date:string){
 return rows.filter(row=>{
  const arrival=text(row.arrival_date).slice(0,10),departure=text(row.departure_date).slice(0,10)
  if(view==='arrivals')return (arrival===date&&['reserved','checked_in'].includes(row.status))||(row.status==='reserved'&&Boolean(arrival)&&arrival<date&&departure>date)
  if(view==='missed')return row.status==='reserved'&&Boolean(availabilityKey(arrival,departure))&&arrival<date&&departure<=date
  if(view==='inhouse')return row.status==='checked_in'
  if(view==='departures')return row.status==='checked_in'&&Boolean(departure)&&departure<=date
  if(view==='upcoming')return row.status==='reserved'&&arrival>date
  return true
 })
}
// The property guest shortlist is not a complete directory. Use the scoped
// reservation response for guests outside that list; explicit false never
// permits check-in even if a stale shortlist contains the customer.
export function reservationGuestRows(reservations:Row[],guests:Row[]=[]):Row[]{
 const byId=new Map(guests.map(guest=>[text(guest.id),guest]))
 for(const reservation of reservations){
  const id=text(reservation.customer)
  if(id&&reservation.guest_registered===true&&text(reservation.guest_name)){
   byId.set(id,{...byId.get(id),id,name:text(reservation.guest_name)})
  }
 }
 return [...byId.values()]
}
export function reservationGuestRegistered(reservation:Row,guests:Map<string,Row>){
 return reservation.guest_registered===true||(reservation.guest_registered!==false&&guests.has(text(reservation.customer)))
}
export function guestLabel(guest:Row|undefined){return text(guest?.name)||'Guest record unavailable'}
export function roomTypeLabel(room:Row|undefined,types:Row[]){return text(types.find(t=>text(t.id)===text(room?.room_type))?.name)||'Room type unavailable'}
export function stayNights(row:Row){
 const a=Date.parse(text(row.arrival_date).slice(0,10)+'T00:00:00Z'),b=Date.parse(text(row.departure_date).slice(0,10)+'T00:00:00Z')
 return Number.isFinite(a)&&Number.isFinite(b)&&b>a?Math.round((b-a)/86400000):null
}
export function roomCounts(rooms:Row[]){
 const sellable=rooms.filter(r=>['ready','vacant','occupied'].includes(roomState(r)))
 return {ready:rooms.filter(r=>roomState(r)==='ready').length,dirty:rooms.filter(r=>roomState(r)==='vacant').length,occupied:rooms.filter(r=>roomState(r)==='occupied').length,sellable:sellable.length}
}
export type FolioBalance={id:string;posted_balance:unknown;checkout_blockers?:unknown[]}
export function billingSummaries(payload:{folios?:FolioBalance[];departures?:{statement?:FolioBalance}[]}):FolioBalance[]{
 const open=Array.isArray(payload?.folios)?payload.folios:[]
 const closed=Array.isArray(payload?.departures)?payload.departures.flatMap(row=>row.statement?.id?[row.statement]:[]):[]
 return [...open,...closed]
}
export function folioBalance(folio:Row|undefined,summaries:FolioBalance[]){
 const summary=folio&&summaries.find(r=>text(r.id)===text(folio.id))
 const value=summary?.posted_balance
 if(value==null||text(value)===''||!Number.isFinite(Number(value)))return {label:'Not verified',tone:'unknown'}
 return {label:'UGX '+Number(value).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2}),tone:Number(value)>0?'due':Number(value)<0?'credit':Array.isArray(summary?.checkout_blockers)&&summary.checkout_blockers.length===0?'clear':'review'}
}
export type FrontOfficeFocus={kind:'booking'|'walkin'|'reservation'|'folio'|'condition'|'assignment'|'assign-room';id?:string;arrival?:string;departure?:string}
