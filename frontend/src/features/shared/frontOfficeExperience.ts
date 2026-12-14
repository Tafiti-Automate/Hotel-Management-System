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
