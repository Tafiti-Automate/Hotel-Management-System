import {confirmAction} from '../lib/systemDialogs'
import { OperationalHeader } from '../components/OperationalWorkspace'
import {OperationMetrics,ReservationTabs} from '../components/FrontOfficeOperations'
import {canAccessRoute,roleKey} from '../lib/access'
import ConfirmTransaction from '../components/ConfirmTransaction'
import {reportingToday} from '../features/shared/profitabilityPeriod'
import {reservationsForView,reservationGuestRows,reservationGuestRegistered,roomTypeLabel,guestLabel,stayNights,billingSummaries,folioBalance,roomState,type ReservationView,type FolioBalance,type FrontOfficeFocus} from '../features/shared/frontOfficeExperience'
import FrontOfficeReports from './FrontOfficeReports'
import GuestLifecycleWorkspace from './GuestLifecycleWorkspace'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import RoomStatusBoard from '../components/RoomStatusBoard'
import ReservationCalendar from '../components/ReservationCalendar'
import FrontDeskPlanningNavigation from '../components/FrontDeskPlanningNavigation'
import FrontDeskMovementCards from '../components/FrontDeskMovementCards'
import type {PlanningView,CalendarRate} from '../features/shared/frontOfficeCalendar'
import { workspaceScope } from '../features/shared/registerContinuity'
import { getSessionGeneration } from '../lib/api'
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { errorMessage, readBackendRecords, readBackendPayload,runBackendAction } from '../lib/api'
import type { Row } from '../lib/data'
import { useApp } from '../state/AppContext'

const val = (item: unknown): string => String(item ?? '').trim()
const lower = (item: unknown): string => val(item).toLowerCase()
const display = (item: unknown): string => val(item).replaceAll('_', ' ') || '—'
const day = (item: unknown): string => val(item).slice(0, 10)
const today=()=>reportingToday()
const isReserved = (row: Row) => lower(row.status) === 'reserved'
const isCheckedIn = (row: Row) => lower(row.status) === 'checked_in'
const isActiveBooking = (row: Row) => isReserved(row) || isCheckedIn(row)
type DataKey = 'rooms' | 'types' | 'reservations' | 'guests' | 'folios'
const datasets: { key: DataKey; endpoint: string; permission: string }[] = [
  { key: 'types',endpoint:'hospitality-room-types',permission:'hospitality.view_roomtype'},
  { key: 'rooms', endpoint: 'hospitality-rooms', permission: 'hospitality.view_room' },
  { key: 'reservations', endpoint: 'hospitality-reservations', permission: 'hospitality.view_reservation' },
  { key: 'guests', endpoint: 'hospitality-guests', permission: 'hospitality.view_propertyguest' },
  { key: 'folios', endpoint: 'hospitality-folios', permission: 'hospitality.view_guestfolio' },
]
const empty = (): Record<DataKey, Row[]> => ({ rooms: [], types:[],reservations: [], guests: [], folios: [] })
const titles: Record<string, string> = {
  'front-office-dashboard': 'Front Office Command Centre',
  'front-office-arrivals': 'Arrivals & Check-in',
  'front-office-inhouse': 'In-house Guests',
  'front-office-departures': 'Departures & Check-out',
  'front-office-assignments': 'Room Assignments & Moves',
  'front-office-housekeeping': 'Housekeeping Status',
  'front-office-guests': 'Guest Profiles',
  'front-office-folios': 'Guest Folios & Billing',
  'front-office-cashier': 'Cashier & Shift Reconciliation',
  'front-office-night-audit': 'Night Audit Review',
  'front-office-reports': 'Front Office Reports',
  'front-office-config': 'Front Office Configuration',
}
const limitations: Record<string, string> = {
  'front-office-departures': 'Use Accommodation Billing to review the folio, settle all charges and complete a scheduled checkout.',
  'front-office-housekeeping': 'Room condition changes require an audit reason. The system will not change guest occupancy through this screen.',
  'front-office-assignments': 'Room moves are checked under a property lock, then recorded in the immutable audit trail. New bookings still begin at Reservations Desk.',
  'front-office-folios': 'Check-in opens the guest folio when the role is authorized. Use Accommodation Billing for contracted rates, nightly charge preparation and posted balances. Use the same workspace for verified bank receipts, deposit allocation and scheduled checkout.',
  'front-office-cashier': 'Cashier custody and financial reconciliation are not interchangeable. This screen does not calculate a tender variance or post receipts.',
  'front-office-night-audit': 'This is a live exception register. Use Hotel Night Audit for completed-date reconciliation and independent approval.',
  'front-office-config': 'Room types and room master data are managed under Room Management. Other configuration requires authorized backend settings.',
}

export default function FrontOfficeWorkspace({section}:{section:string}) {
  const app=useApp()
  const scope=workspaceScope(getSessionGeneration(),app.user,app.currentBranch,section)
  if(section==='front-office-reports')return <FrontOfficeReports key={scope}/>
  if(section==='front-office-guests')return <GuestLifecycleWorkspace key={scope} onReviewReservation={id=>app.navTo('front-desk-reservations','Reservations Desk',{kind:'reservation',id})}/>
  return <ScopedFrontOffice key={scope} section={section}/>
}
function ScopedFrontOffice({ section }: { section: string }) {
  const app = useApp()
  const property = val(app.user.branchId)
  const permissions = app.user.permissions
  const permissionKey = permissions.join('|')
  const [records, setRecords] = useState<Record<DataKey, Row[]>>(empty)
  const [failures, setFailures] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [loaded,setLoaded]=useState(false)
  const [saving, setSaving] = useState(false)
  const [search, setSearch] = useState('')
  const [view,setView]=useState<ReservationView>('arrivals')
  const [page,setPage]=useState(1)
  const [readyFocus,setReadyFocus]=useState(0)
  const [movementView,setMovementView]=useState<ReservationView|'property'>('property')
  const [rates,setRates]=useState<CalendarRate[]>([])
  const [roomView,setRoomView]=useState<PlanningView>('status')
  const [balances,setBalances]=useState<FolioBalance[]>([])
  const dashboard=section==='front-office-dashboard'
  const canBilling=canAccessRoute(app.user,'accommodation-billing')
  const [selectedBusinessDate, setBusinessDate] = useState(today)
  const businessDate=dashboard?today():selectedBusinessDate
  const [selectedRoom, setSelectedRoom] = useState('')
  const [condition, setCondition] = useState('')
  const [reason, setReason] = useState('')
  const [selectedReservation, setSelectedReservation] = useState('')
  const [targetRoom, setTargetRoom] = useState('')
  const [preferredAssignmentRoom,setPreferredAssignmentRoom]=useState('')
  const [moveReason, setMoveReason] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionSuccess, setActionSuccess] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    const allowed = datasets.filter(d => permissions.includes(d.permission))
    const balanceRequest=canBilling?readBackendPayload<{folios:FolioBalance[];departures?:{statement?:FolioBalance}[];plans?:CalendarRate[]}>('hospitality-accommodation-billing').then(payload=>({balances:billingSummaries(payload),rates:Array.isArray(payload.plans)?payload.plans:[]})).catch(()=>({balances:[] as FolioBalance[],rates:[] as CalendarRate[]})):Promise.resolve({balances:[] as FolioBalance[],rates:[] as CalendarRate[]})
    const results = await Promise.allSettled(allowed.map(d => readBackendRecords(d.endpoint)))
    const rows = empty()
    const errors: string[] = []
    results.forEach((result, index) => {
      const source = allowed[index]
      if (result.status === 'rejected') {
        errors.push(source.key + ': ' + errorMessage(result.reason))
      } else {
        // The guest endpoint is already property-scoped and its serializer
        // intentionally has no branch field. Never filter it by a missing field.
        rows[source.key] = source.key === 'guests'
          ? result.value : result.value.filter(row => val(row.branch) === property)
      }
    })
    const billing=await balanceRequest;setBalances(billing.balances);setRates(billing.rates)
    rows.guests=reservationGuestRows(rows.reservations,rows.guests)
    setRecords(rows)
    setFailures(errors)
    setLoaded(true)
    setLoading(false)
  }, [property, permissionKey,canBilling])
  useEffect(() => { void load() }, [load])

  const roomById = useMemo(() => new Map(records.rooms.map(r => [val(r.id), r])), [records.rooms])
  const guestById = useMemo(() => new Map(records.guests.map(r => [val(r.id), r])), [records.guests])
  const roomLabel = (r: Row) => val(roomById.get(val(r.room))?.number) || 'Unassigned'
  const guestName=(r:Row)=>guestLabel(guestById.get(val(r.customer)))
  const folioFor=(r:Row)=>records.folios.find(f=>val(f.reservation)===val(r.id))
  const matches = (values: unknown[]) => !search.trim() ||
    values.some(item => lower(item).includes(search.trim().toLowerCase()))
  const reservations = records.reservations
  const filterRows = useMemo(() => {
    if(dashboard)return reservationsForView(reservations,view,businessDate)
    if (section === 'front-office-arrivals') return reservationsForView(reservations,view==='missed'?'missed':'arrivals',businessDate).filter(isReserved)
    if (section === 'front-office-inhouse') return reservations.filter(isCheckedIn)
    if (section === 'front-office-departures') return reservations.filter(r => isCheckedIn(r) && day(r.departure_date) <= businessDate)
    if (section === 'front-office-assignments') return reservations.filter(isActiveBooking)
    if (section === 'front-office-night-audit') return reservations.filter(r => isCheckedIn(r) && day(r.departure_date) < businessDate)
    return reservations
  }, [reservations, section, businessDate,dashboard,view])
  const pendingMove = reservations.find(r => val(r.id) === selectedReservation)
  const destinationOptions = records.rooms.filter(room =>
    room.is_active !== false && lower(room.status) === 'vacant' &&
    val(room.id) !== val(pendingMove?.room) &&
    (!pendingMove || isReserved(pendingMove) || ['clean', 'inspected'].includes(lower(room.housekeeping_status))) &&
    (!pendingMove || !reservations.some(other =>
      val(other.id) !== val(pendingMove.id) && val(other.room) === val(room.id) &&
      isActiveBooking(other) && day(other.arrival_date) < day(pendingMove.departure_date) &&
      day(other.departure_date) > day(pendingMove.arrival_date)
    ))
  )
  const roomRegister = section === 'front-office-housekeeping' || section === 'front-office-config'
  const guestRegister = section === 'front-office-guests'
  const folioRegister = section === 'front-office-folios'
  const showingDate = ['front-office-arrivals','front-office-departures','front-office-night-audit'].includes(section)
  const canChangeRooms = permissions.includes('hospitality.change_room')
  const canMoveReservations = permissions.includes('hospitality.change_reservation')
  const hasDataAccess = (dataset: DataKey) => permissions.includes(datasets.find(d => d.key === dataset)!.permission)
  const confirmed=(dataset:DataKey)=>loaded&&!failures.some(error=>error.startsWith(dataset+':'))&&hasDataAccess(dataset)
  const go = (route: string, label: string,focus?:FrontOfficeFocus) => app.navTo(route, label,focus)
  const showView=(next:ReservationView)=>{setView(next);setPage(1);setSearch('');setMovementView(next);setRoomView('status')}
  const booking=(kind:'booking'|'walkin',id?:string)=>go('front-desk-reservations','Reservations Desk',{kind,id})
  const canCheckIn=roleKey(app.user)==='front office manager'&&canMoveReservations
  const checkInEligible=(r:Row)=>canCheckIn&&confirmed('rooms')&&confirmed('reservations')&&isReserved(r)&&day(r.arrival_date)<=today()&&day(r.departure_date)>today()&&(r.guest_registered===true||(confirmed('guests')&&reservationGuestRegistered(r,guestById)))&&roomState(roomById.get(val(r.room))||{})==='ready'
  const canBook=permissions.includes('hospitality.add_reservation')&&canAccessRoute(app.user,'front-desk-reservations')
  const review=(r:Row)=>go('front-desk-reservations','Reservations Desk',{kind:'reservation',id:val(r.id)})
  const folio=(r:Row)=>go('accommodation-billing','Accommodation Billing',{kind:'folio',id:val(folioFor(r)?.id)})
  const focus=app.frontOfficeFocus
  useEffect(()=>{
    if(!focus||focus.route!==section)return
    const scope=[getSessionGeneration(),app.user.id,app.user.branchId,app.currentBranch].join('|')
    if(focus.scope===scope&&focus.id){
     if(focus.kind==='condition'&&section==='front-office-housekeeping')setSelectedRoom(focus.id)
     if(focus.kind==='assignment'&&section==='front-office-assignments')setSelectedReservation(focus.id)
     if(focus.kind==='assign-room'&&section==='front-office-assignments')setPreferredAssignmentRoom(focus.id)
    }
    app.consumeFrontOfficeFocus()
  },[focus,section])
  const matched=filterRows.filter(r=>matches([r.reference,r.status,roomLabel(r),guestName(r),roomTypeLabel(roomById.get(val(r.room)),records.types)]))
  const totalPages=Math.max(1,Math.ceil(matched.length/25)),currentPage=Math.min(page,totalPages)
  const registerRows=matched.slice((currentPage-1)*25,currentPage*25)

  const checkIn=async(r:Row)=>{
   if(saving||loading||!checkInEligible(r))return
   setSaving(true);setActionError('');setActionSuccess('')
   try{await runBackendAction('hospitality-reservations',val(r.id),'check-in');await load();setActionSuccess('Guest checked in; guest folio opened where authorized. No charges or payments posted.')}
   catch(e){setActionError(errorMessage(e))}
   finally{setSaving(false)}
  }
  const saveRoomCondition = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canChangeRooms || !confirmed('rooms') || loading || !records.rooms.some(r=>val(r.id)===selectedRoom) || !condition || reason.trim().length < 8 || saving) return
    if (!(await confirmAction('Confirm this audited room condition change?'))) return
    setSaving(true); setActionError(''); setActionSuccess('')
    try {
      await runBackendAction('hospitality-rooms', selectedRoom, 'change-condition', {condition, reason: reason.trim()})
      setSelectedRoom(''); setCondition(''); setReason('')
      await load()
      setActionSuccess('Room condition changed successfully. The action was audited.')
    } catch (error) { setActionError(errorMessage(error)) }
    finally { setSaving(false) }
  }
  const saveRoomMove = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canMoveReservations || !confirmed('rooms') || !confirmed('reservations') || loading || !pendingMove || !targetRoom || !destinationOptions.some(r=>val(r.id)===targetRoom) || moveReason.trim().length < 8 || saving) return
    if (!(await confirmAction('Move this guest to the selected room? An occupied source room will become dirty.'))) return
    setSaving(true); setActionError(''); setActionSuccess('')
    try {
      await runBackendAction('hospitality-reservations', selectedReservation, 'move-room',
        {target_room: targetRoom, reason: moveReason.trim()})
      setSelectedReservation(''); setTargetRoom(''); setMoveReason('');setPreferredAssignmentRoom('')
      await load()
      setActionSuccess('Guest room move completed and recorded in the audit trail.')
    } catch (error) { setActionError(errorMessage(error)) }
    finally { setSaving(false) }
  }

  return <div className="hs-workspace">
    <OperationalHeader area="Front Office Management · Property-scoped PMS" title={titles[section]||'Front Office'} icon="hotel"
      description={dashboard?'Manage arrivals, in-house stays, room readiness and departures from one workspace.':"Current hotel operational records, with backend-controlled room and reservation changes."}
      actions={<div className="hs-inline-actions">{dashboard&&canBook&&<><button className="hs-button hs-button-primary" onClick={()=>booking('booking')}>+ New Reservation</button>{canCheckIn&&<button className="hs-button" onClick={()=>booking('walkin')}>Quick Walk-In</button>}</>}<button className="hs-button" type="button" disabled={loading||saving} onClick={()=>void load()}>{loading?'Refreshing…':'Refresh'}</button></div>}/>
    {!property && <div className="hs-notice hs-notice-error" role="alert">This account has no assigned property. Contact the administrator.</div>}
    {limitations[section] && <div className="hs-notice hs-notice-info" role="status">{limitations[section]}</div>}
    {section==='front-office-housekeeping'&&<button className="hs-button" onClick={()=>go('housekeeping-centre','Housekeeping Management')}>Open Housekeeping Management</button>}
    {section==='front-office-night-audit'&&<button className="hs-button" onClick={()=>go('hotel-night-audit','Hotel Night Audit')}>Open Hotel Night Audit</button>}
    {['front-office-folios','front-office-departures'].includes(section)&&<button className="hs-button" onClick={()=>go('accommodation-billing','Accommodation Billing')}>Open Accommodation Billing & Checkout</button>}
    {loading && <div className="hs-notice hs-notice-info" role="status">Loading property records…</div>}
    {failures.map(error => <div key={error} className="hs-notice hs-notice-error" role="alert">{error}</div>)}
    {actionError && !selectedRoom&&!selectedReservation&&!preferredAssignmentRoom&& <div className="hs-notice hs-notice-error" role="alert">{actionError}</div>}
    {actionSuccess && <div className="hs-notice hs-notice-success" role="status">{actionSuccess}</div>}
    {dashboard?<OperationMetrics rooms={records.rooms} reservations={reservations} date={businessDate} roomReady={confirmed('rooms')&&!loading} reservationReady={confirmed('reservations')&&!loading} onView={showView} onRooms={()=>{setRoomView('status');setMovementView('property');setReadyFocus(n=>Math.abs(n)+1)}} onAllRooms={()=>{setRoomView('status');setMovementView('property');setReadyFocus(n=>-Math.abs(n)-1)}}/>:null}
    {dashboard&&<FrontDeskPlanningNavigation view={roomView} onChange={setRoomView}/>}
    {dashboard&&roomView==='status'&&<FrontDeskMovementCards onFolio={canBilling?f=>go('accommodation-billing','Accommodation Billing',{kind:'folio',id:val(f.id)}):undefined} rooms={records.rooms} types={records.types} reservations={reservations} guests={records.guests} folios={confirmed('folios')?records.folios:[]} balances={loading?[]:balances} date={businessDate} ready={confirmed('rooms')&&confirmed('reservations')&&!loading} view={movementView} onView={v=>{setMovementView(v);if(v!=='property'){setView(v);setPage(1);setSearch('')}}} onReview={canAccessRoute(app.user,'front-desk-reservations')?review:undefined}/>}
    {dashboard&&roomView!=='status'&&<ReservationCalendar mode={roomView} rates={loading?[]:rates} folios={confirmed('folios')?records.folios:[]} balances={loading?[]:balances} onFolio={canBilling?f=>go('accommodation-billing','Accommodation Billing',{kind:'folio',id:val(f.id)}):undefined} rooms={records.rooms} types={records.types} reservations={reservations} guests={records.guests} ready={confirmed('rooms')&&confirmed('reservations')} refreshing={loading||saving} today={businessDate} onReview={canAccessRoute(app.user,'front-desk-reservations')?review:undefined} onBook={canBook?(room,arrival,departure)=>go('front-desk-reservations','Reservations Desk',{kind:'booking',id:val(room.id),arrival,departure}):undefined}/>}
    {((dashboard&&roomView==='status'&&movementView==='property')||section==='front-office-housekeeping')&&hasDataAccess('rooms')&&<RoomStatusBoard sage={dashboard} date={businessDate} rates={loading?[]:rates} folios={confirmed('folios')?records.folios:[]} balances={loading?[]:balances} readyFocus={readyFocus} rooms={records.rooms} types={records.types} reservations={reservations} guests={records.guests} ready={confirmed('rooms')} refreshing={loading} failed={failures.some(e=>e.startsWith('rooms:'))} actions={r=><div className="axis-fo-drawer-actions">
      {canBook&&canCheckIn&&roomState(r)==='ready'&&<button className="hs-button hs-button-primary" onClick={()=>booking('walkin',val(r.id))}>Walk-in for this room</button>}
      {confirmed('reservations')&&reservations.find(x=>val(x.room)===val(r.id)&&isReserved(x))&&<button className="hs-button" onClick={()=>review(reservations.find(x=>val(x.room)===val(r.id)&&isReserved(x))!)}>Review assigned arrival</button>}
      {canMoveReservations&&roomState(r)==='ready'&&confirmed('reservations')&&reservations.some(x=>isReserved(x)&&day(x.arrival_date)<=businessDate&&day(x.departure_date)>businessDate)&&<button className="hs-button" onClick={()=>{setPreferredAssignmentRoom(val(r.id));setSelectedReservation('');setTargetRoom('');setMoveReason('');setActionError('')}}>Assign pending arrival</button>}
      {canMoveReservations&&confirmed('reservations')&&reservations.find(x=>val(x.room)===val(r.id)&&isActiveBooking(x))&&<button className="hs-button" onClick={()=>{setSelectedReservation(val(reservations.find(x=>val(x.room)===val(r.id)&&isActiveBooking(x))?.id));setPreferredAssignmentRoom('');setTargetRoom('');setMoveReason('');setActionError('')}}>Room assignment / move</button>}
      {canChangeRooms&&<button className="hs-button" onClick={()=>{setSelectedRoom(val(r.id));setCondition('');setReason('');setActionError('')}}>Change condition / out of order</button>}
    </div>}/>}
    {dashboard&&<nav className="axis-fo-command-links" aria-label="Front office operations">
      {([
        ['front-desk-reservations','Reservations Desk'],['front-desk-rooms','Room Management'],
        ['front-office-housekeeping','Housekeeping Status'],['front-office-folios','Guest Folios'],
        ['front-office-cashier','Cashier Reconciliation'],['front-office-night-audit','Night Audit Review'],
        ['front-office-reports','Reports & Analytics'],
      ] as const).filter(([route])=>canAccessRoute(app.user,route)).map(([route,label])=><button type="button" key={route} className="hs-button" onClick={()=>go(route,label)}>{label}</button>)}
    </nav>}
    {!dashboard&&<div className="hs-inline-actions">
      {canAccessRoute(app.user,'front-desk-reservations')&&<button type="button" className="hs-button hs-button-primary" onClick={() => go('front-desk-reservations', 'Reservation Management')}>Reservations Desk</button>}
      {canAccessRoute(app.user,'front-desk-rooms')&&<button type="button" className="hs-button" onClick={() => go('front-desk-rooms', 'Room Management')}>Room Management</button>}
    </div>}
    <section className="hs-panel axis-fo-table" id="axis-fo-register">
      <div className="hs-panel-head"><h2>{roomRegister ? 'Room condition register' : guestRegister ? 'Registered property guests' :
        folioRegister ? 'Guest folio containers' : section === 'front-office-night-audit' ? 'Overdue in-house exceptions' : 'Reservations register'}</h2>
        <span>{dashboard?businessDate:'Live property data'}</span></div>
      {dashboard&&<ReservationTabs rows={reservations} date={businessDate} view={view} onChange={v=>{setView(v);setPage(1)}} ready={confirmed('reservations')&&!loading}/>}
      {section==='front-office-arrivals'&&<div className="hs-inline-actions hs-panel-body" role="group" aria-label="Arrival queues">{(['arrivals','missed'] as const).map(v=><button type="button" key={v} className={'hs-button '+(view===v?'hs-button-primary':'')} aria-pressed={view===v} onClick={()=>{setView(v);setPage(1);setSearch('')}}>{v==='arrivals'?'Pending arrivals':'Missed arrivals'} · {confirmed('reservations')&&!loading?reservationsForView(reservations,v,businessDate).filter(isReserved).length:'—'}</button>)}{view==='missed'&&<p className="hs-notice hs-notice-info">Booked dates have elapsed without check-in. Review each reservation before deciding its disposition.</p>}</div>}
      <div className="hs-panel-body" style={{display:'flex',gap:12,flexWrap:'wrap'}}>
        <label>Search<input type="search" value={search} onChange={e => {setSearch(e.target.value);setPage(1)}} placeholder="Search by number, status or guest"/></label>
        {showingDate && <label>Business date<input type="date" value={businessDate} onChange={e => {setBusinessDate(e.target.value);setPage(1)}}/></label>}
      </div>
      <div className="hs-table-wrap" role="region" aria-label="Scrollable front-office records" tabIndex={0}><table className="hs-table">
      {roomRegister ? <>
        <thead><tr><th>Room</th><th>Floor</th><th>Occupancy</th><th>Housekeeping</th><th>Active</th><th>Action</th></tr></thead>
        <tbody>{records.rooms.filter(r => matches([r.number,r.floor,r.status,r.housekeeping_status])).map(r => <tr key={val(r.id)}>
          <td><strong>{display(r.number)}</strong></td><td>{display(r.floor)}</td><td>{display(r.status)}</td>
          <td>{display(r.housekeeping_status)}</td><td>{r.is_active === false ? 'No' : 'Yes'}</td>
          <td>{section === 'front-office-housekeeping' && canChangeRooms ?
            <button className="hs-button" type="button" disabled={saving} onClick={() => {setSelectedRoom(val(r.id));setCondition('');setReason('');setActionError('')}}>Change condition</button> : '—'}</td>
        </tr>)}</tbody>
      </> : guestRegister ? <>
        <thead><tr><th>Guest name</th><th>Telephone</th><th>Email</th><th>Nationality</th></tr></thead>
        <tbody>{records.guests.filter(r => matches([r.name,r.phone,r.email])).map(r => <tr key={val(r.id)}>
          <td>{display(r.name)}</td><td>{display(r.phone)}</td><td>{display(r.email)}</td><td>{display(r.nationality)}</td>
        </tr>)}</tbody>
      </> : folioRegister ? <>
        <thead><tr><th>Reservation</th><th>Room</th><th>Status</th><th>Balance</th></tr></thead>
        <tbody>{records.folios.filter(r => matches([r.reservation,r.status])).map(r => {
          const reservation = reservations.find(x => val(x.id) === val(r.reservation))
          return <tr key={val(r.id)}><td>{reservation ? display(reservation.reference) : 'Restricted'}</td>
            <td>{reservation ? roomLabel(reservation) : '—'}</td><td>{display(r.status)}</td>
            <td>{r.balance == null ? 'Not posted' : display(r.balance)}</td></tr>
        })}</tbody>
      </> : <>
        <thead><tr><th>Reference</th><th>Guest</th><th>Room / type</th><th>Arrival</th><th>Departure</th><th>Nights</th><th>Status</th><th>Posted balance</th><th>Action</th></tr></thead>
        <tbody>{registerRows.map(r => <tr key={val(r.id)}>
          <td><strong>{display(r.reference)}</strong></td><td>{guestName(r)}</td>
          <td><strong>{roomLabel(r)}</strong><small className="axis-reservation-guest" style={{display:'block'}}>{roomTypeLabel(roomById.get(val(r.room)),records.types)}</small></td><td>{display(r.arrival_date)}</td><td>{display(r.departure_date)}</td><td>{stayNights(r)??'—'}</td><td><span className="hs-pill">{display(r.status)}</span></td><td><span className="axis-fo-balance" data-tone={folioBalance(folioFor(r),loading?[]:balances).tone}>{folioBalance(folioFor(r),loading?[]:balances).label}</span></td>
          <td>{section === 'front-office-assignments' && isActiveBooking(r) && canMoveReservations ?
            <button type="button" className="hs-button" disabled={saving} onClick={() => {setSelectedReservation(val(r.id));setTargetRoom(preferredAssignmentRoom||'');setMoveReason('');setActionError('')}}>Move room</button>
            : isReserved(r)&&checkInEligible(r)?<ConfirmTransaction title="Confirm check-in" description={r.has_agreement?"Verify guest identity and room readiness. Check-in opens the guest folio without posting charges.":"Rate agreement is missing. Finance must confirm it before accommodation charges or checkout. Verify guest identity and room readiness before continuing."} confirmLabel="Check in guest" className="hs-button hs-button-primary" disabled={saving||loading} onConfirm={()=>checkIn(r)}>Check in</ConfirmTransaction>:isReserved(r) ? <button type="button" className="hs-button" disabled={loading} onClick={() => review(r)}>{day(r.departure_date)<=businessDate?'Review reservation':'Review check-in'}</button> : isCheckedIn(r)&&canBilling&&folioFor(r)?<button className="hs-button" disabled={loading} onClick={()=>folio(r)}>{day(r.departure_date)<=businessDate?'Review checkout':'View folio'}</button>:<button className="hs-button" onClick={()=>review(r)}>View reservation</button>}</td>
        </tr>)}</tbody>
      </>}
      </table>
      {!loading && !failures.length && (roomRegister && !records.rooms.length || guestRegister && !records.guests.length ||
        folioRegister && !records.folios.length || !roomRegister && !guestRegister && !folioRegister && !matched.length) &&
        <div className="hs-empty">No matching records for this property and selection.</div>}
      </div>
      {!roomRegister&&!guestRegister&&!folioRegister&&<div className="axis-audit-pager"><span>Page {currentPage} of {totalPages}</span><div className="hs-inline-actions"><button className="hs-button" disabled={currentPage<=1} onClick={()=>setPage(currentPage-1)}>Previous</button><button className="hs-button" disabled={currentPage>=totalPages} onClick={()=>setPage(currentPage+1)}>Next</button></div></div>}
    </section>
      {!!selectedRoom && canChangeRooms && <FrontOfficeDialog title={'Change condition · Room '+display(roomById.get(selectedRoom)?.number)} busy={saving} onClose={async ()=>{if(!reason.trim()||(await confirmAction('Discard the unsaved condition change?'))){setSelectedRoom('');setReason('');setCondition('');setActionError('')}}}>
      {actionError&&<div className="hs-notice hs-notice-error" role="alert">{actionError}</div>}<form className="hs-panel-body hs-booking-form" onSubmit={e => void saveRoomCondition(e)}>
        <label>New condition<select required value={condition} disabled={saving} onChange={e => setCondition(e.target.value)}>
          <option value="">Choose condition</option><option value="dirty">Dirty</option><option value="clean">Clean</option>
          <option value="inspected">Inspected</option><option value="out_of_order">Out of order</option>
          <option value="return_to_service">Return to service</option></select></label>
        <label>Reason<textarea required minLength={8} maxLength={250} rows={2} value={reason}
          onChange={e => setReason(e.target.value)} placeholder="Reason (8–250 characters)" disabled={saving}/></label>
        <div className="hs-inline-actions">
          <button type="submit" className="hs-button hs-button-primary" disabled={!confirmed('rooms')||loading||!condition || reason.trim().length < 8 || saving}>Save room condition</button>
          <button type="button" className="hs-button" onClick={() => setSelectedRoom('')} disabled={saving}>Cancel</button>
        </div>
      </form></FrontOfficeDialog>}

      {(!!selectedReservation||!!preferredAssignmentRoom)&&canMoveReservations&&<FrontOfficeDialog title={preferredAssignmentRoom?'Assign pending arrival · Room '+display(roomById.get(preferredAssignmentRoom)?.number):'Move reservation · '+display(pendingMove?.reference)} busy={saving} onClose={async ()=>{if(!moveReason.trim()||(await confirmAction('Discard this unsaved assignment or move?'))){setSelectedReservation('');setPreferredAssignmentRoom('');setTargetRoom('');setMoveReason('');setActionError('')}}}>
      {actionError&&<div className="hs-notice hs-notice-error" role="alert">{actionError}</div>}
      {preferredAssignmentRoom&&<div className="hs-panel-body"><strong>Assign ready room {display(roomById.get(preferredAssignmentRoom)?.number)}</strong><p>Select a pending arrival below. The system rechecks room availability, capacity and conflicts before saving.</p><label>Pending arrival<select disabled={saving} value={selectedReservation} onChange={e=>{setSelectedReservation(e.target.value);setTargetRoom(preferredAssignmentRoom);setMoveReason('')}}><option value="">Select reservation</option>{reservations.filter(r=>isReserved(r)&&day(r.arrival_date)<=businessDate&&day(r.departure_date)>businessDate&&val(r.room)!==preferredAssignmentRoom).map(r=><option key={val(r.id)} value={val(r.id)}>{display(r.reference)} · {guestName(r)}</option>)}</select></label></div>}

      {!!selectedReservation&&<form className="hs-panel-body hs-booking-form" onSubmit={e => void saveRoomMove(e)}>
        <p>Current room: {pendingMove ? roomLabel(pendingMove) : '—'}. Availability is verified again at submission.</p>
        <label>Destination room<select required value={targetRoom} disabled={saving} onChange={e => setTargetRoom(e.target.value)}>
          <option value="">Select an eligible room</option>{destinationOptions.map(r => <option key={val(r.id)} value={val(r.id)}>Room {val(r.number)} · {display(r.housekeeping_status)}</option>)}
        </select></label>
        <label>Reason<textarea required minLength={8} maxLength={250} rows={2} value={moveReason}
          onChange={e => setMoveReason(e.target.value)} placeholder="Reason (8–250 characters)" disabled={saving}/></label>
        <div className="hs-inline-actions"><button className="hs-button hs-button-primary" type="submit" disabled={!confirmed('rooms')||!confirmed('reservations')||loading||!targetRoom || !destinationOptions.some(r=>val(r.id)===targetRoom) || moveReason.trim().length < 8 || saving}>Confirm room move</button>
          <button type="button" className="hs-button" onClick={() => {setSelectedReservation('');setPreferredAssignmentRoom('');setTargetRoom('');setMoveReason('')}} disabled={saving}>Cancel</button></div>
      </form>}</FrontOfficeDialog>}
    {section === 'front-office-dashboard' && <div className="hs-notice hs-notice-info">Revenue and financial occupancy rates cannot be certified without a posted accommodation and payment ledger.</div>}
    {section === 'front-office-reports' && <div className="hs-notice hs-notice-info">These are live operating figures, not completed finance or statutory reports.</div>}
    {section === 'front-office-config' && <div className="hs-notice hs-notice-info">Authorized master-data changes are available from Room Management. This view does not silently alter operational settings.</div>}
  </div>
}
