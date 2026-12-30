import type {ApiStatus} from '../../lib/api'
export type SnapshotMode='none'|'core'|'full'
// Only routes inspected to use their own endpoint data and no shared entity
// collections or shared create/edit forms. New routes default to full.
const independent=new Set([
 'retail-devices','retail-performance','retail-returns','retail-checkout','retail-catalogue','retail-checkout-preview','security-centre','audit-log','ledgers','batches','bar-pos','kitchen-display','pos-operations-management','front-desk-reservations',
 'front-office-booking-centre','front-office-billing-windows','front-office-day-close','hotel-night-audit','front-office-dashboard','front-office-arrivals','front-office-inhouse','front-office-departures',
 'front-office-assignments','front-office-housekeeping','front-office-guests','front-office-guest-services','front-office-folios',
 'front-office-cashier','front-office-night-audit','front-office-reports','front-office-config',
 'housekeeping-centre','maintenance-centre','laundry-centre','minibar-centre',
 'events-centre','recreation-centre','lost-property-centre','procurement-intelligence',
])
export const requiresSharedSnapshot=(route:string)=>!independent.has(route)
export const workspaceAvailable=(route:string,mode:SnapshotMode)=>mode==='full'||(mode==='core'&&!requiresSharedSnapshot(route))
export function workspaceStatus(route:string,mode:SnapshotMode,status:ApiStatus,coreSyncedAt:number|null):ApiStatus{
 if(!requiresSharedSnapshot(route)&&coreSyncedAt!==null&&mode!=='none')return 'live'
 if(requiresSharedSnapshot(route)&&mode!=='full'&&status==='live')return 'loading'
 return status
}

