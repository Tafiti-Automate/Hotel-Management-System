import {confirmAction, promptAction} from '../lib/systemDialogs'
import { normalizeContactPhone, normalizeContactEmail, normalizeMomoPhone } from '../lib/contactValidation'
import { OperationalHeader } from '../components/OperationalWorkspace'
import OverviewAnalytics from '../components/OverviewAnalytics'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import GuestLifecycleWorkspace from './GuestLifecycleWorkspace'
import PropertyGuestPicker from '../components/PropertyGuestPicker'
import RoomStatusBoard from '../components/RoomStatusBoard'
import ReservationCalendar from '../components/ReservationCalendar'
import FrontDeskPlanningNavigation from '../components/FrontDeskPlanningNavigation'
import FrontDeskMovementCards from '../components/FrontDeskMovementCards'
import type {PlanningView,CalendarRate} from '../features/shared/frontOfficeCalendar'
import { validCalendarDate } from '../features/shared/frontOfficeCalendar'
import ConfirmTransaction from '../components/ConfirmTransaction'
import { workspaceScope } from '../features/shared/registerContinuity'
import { getSessionGeneration, captureSessionGuard } from '../lib/api'
import {OperationMetrics,ReservationTabs} from '../components/FrontOfficeOperations'
import {reportingToday} from '../features/shared/profitabilityPeriod'
import {availabilityKey,reservationMatches,reservationsForView,reservationGuestRows,reservationGuestRegistered,roomState,roomTypeLabel,guestLabel,stayNights,billingSummaries,folioBalance,type ReservationView,type FolioBalance} from '../features/shared/frontOfficeExperience'
import { canAccessRoute,roleKey } from '../lib/access'
import { ApiHttpError } from '../features/shared/httpError'
import { exactMenuItem, mergeConfirmedLine, matchesPendingLine, type PendingDraft } from '../features/shared/posDraftInteraction'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Icon } from '../components/Icon'
import MenuItemPhoto from '../components/MenuItemPhoto'
import RestaurantTableCard from '../components/RestaurantTableCard'
import { tableServiceState,tableServiceLabel,tableServiceCounts,openTableCheck,filterServiceTables,filterServiceChecks,ticketAgeLabel,orderProgress,type TableServiceState,type ServiceCheckView } from '../features/shared/fbPresentation'
import { menuSubcategory } from '../features/shared/menuCatalogue'
import { createBackendRecord, updateBackendRecord, errorMessage, readBackendPayload, readBackendRecords, runBackendAction } from '../lib/api'
import type { Row } from '../lib/data'
import { configurePrint, type PrinterProfile, type DocumentOptions } from '../lib/posPrint'
import { useApp } from '../state/AppContext'

const val = (x: unknown) => String(x ?? '').trim()
const generateRef = (prefix: string) => prefix + '-' + crypto.randomUUID().slice(0, 12).toUpperCase()

function Notice({ message, kind = 'error' }: { message: string; kind?: 'error' | 'success' | 'info' }) {
  if (!message) return null
  return <div className={`hs-notice hs-notice-${kind}`} role={kind === 'error' ? 'alert' : 'status'}>{message}</div>
}
function PageHeader({ eyebrow, title, subtitle, refresh, busy }: { eyebrow: string; title: string; subtitle: string; refresh: () => void; busy: boolean }) {
  return <OperationalHeader area={eyebrow} title={title} description={subtitle} icon={title.includes('Kitchen')?'restaurant':title.includes('POS')?'point_of_sale':'hotel'}
    actions={<button type="button" className="hs-button" disabled={busy} onClick={refresh}><Icon name="refresh" size={16}/> Refresh</button>}/>
}
function Metric({ label, value }: { label: string; value: string | number }) {
  return <div className="hs-metric"><span>{label}</span><strong>{value}</strong></div>
}

export function ReceptionWorkspace(){
  const app=useApp()
  return <ScopedReception key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'reception')}/>
}
function ScopedReception() {
  const app = useApp()
  const canCreate = app.user.permissions.includes('hospitality.add_reservation')
  const [rooms, setRooms] = useState<Row[]>([])
  const [types,setTypes]=useState<Row[]>([])
  const [balances,setBalances]=useState<FolioBalance[]>([])
  const [bookingOpen,setBookingOpen]=useState(false)
  const [guestFormOpen,setGuestFormOpen]=useState(false)
  const [readyFocus,setReadyFocus]=useState(0)
  const [movementView,setMovementView]=useState<ReservationView|'property'>('property')
  const [rates,setRates]=useState<CalendarRate[]>([])
  const [roomView,setRoomView]=useState<PlanningView>('status')
  const [walkIn,setWalkIn]=useState(false)
  const [preferredRoom,setPreferredRoom]=useState('')
  const [focusedReservation,setFocusedReservation]=useState('')
  const [reviewId,setReviewId]=useState('')
  const [guestMode,setGuestMode]=useState<{guestId?:string;reservationId?:string}|null>(null)
  const canViewGuestLifecycle=app.user.permissions.includes('hospitality.view_propertyguest')&&app.user.permissions.includes('hospitality.view_reservation')
  const date=reportingToday()
  const canBilling=canAccessRoute(app.user,'accommodation-billing')
  const [reservations, setReservations] = useState<Row[]>([])
  const [available, setAvailable] = useState<Row[]>([])
  const [busy, setBusy] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [arrival, setArrival] = useState(reportingToday())
  const [departure, setDeparture] = useState('')
  const [guest, setGuest] = useState('')
  const [guests, setGuests] = useState<Row[]>([])
  const [registeredGuest,setRegisteredGuest]=useState<Row|null>(null)
  const canRegisterGuest=app.user.permissions.includes('hospitality.add_propertyguest')
  const [folios, setFolios] = useState<Row[]>([])
  const [newGuestName, setNewGuestName] = useState('')
  const [newGuestPhone, setNewGuestPhone] = useState('')
  const [newGuestNationality, setNewGuestNationality] = useState('')
  const [reference, setReference] = useState('')
  const [room, setRoom] = useState('')
  const [notes, setNotes] = useState('')
  const [rateOptions,setRateOptions]=useState<Row[]>([])
  const [rateId,setRateId]=useState('')
  const [rateEvidence,setRateEvidence]=useState('')
  const [rateState,setRateState]=useState<'idle'|'loading'|'ready'|'error'>('idle')
  const [rateRevision,setRateRevision]=useState(0)
  const [adults,setAdults]=useState('1')
  const [children,setChildren]=useState('0')
  const chosenRate=rateOptions.find(r=>val(r.id)===rateId)
  const [rateScope,setRateScope]=useState('')
  const bookingRateScope=room+'|'+arrival+'|'+departure
  const validRateOptions=rateState==='ready'&&rateScope===bookingRateScope
  const rateFormReady=validRateOptions&&(!rateOptions.length||(Boolean(chosenRate)&&rateEvidence.trim().length>=12))

  const [verifiedDates,setVerifiedDates]=useState('')
  const availabilityReady=Boolean(verifiedDates&&verifiedDates===availabilityKey(arrival,departure))
  const datesRef=useRef('');datesRef.current=availabilityKey(arrival,departure)
  const availabilityRequest=useRef(0)
  const [availabilityBusy,setAvailabilityBusy]=useState(false)
  const [loaded,setLoaded]=useState(false)
  const [loadFailed,setLoadFailed]=useState(false)
  const [registerSearch,setRegisterSearch]=useState('')
  const [registerFilter,setRegisterFilter]=useState<ReservationView>('arrivals')
  const [registerPage,setRegisterPage]=useState(1)
  const changeDate=(which:'arrival'|'departure',value:string)=>{
    availabilityRequest.current++
    datesRef.current=availabilityKey(which==='arrival'?value:arrival,which==='departure'?value:departure)
    if(which==='arrival')setArrival(value);else setDeparture(value)
    setVerifiedDates('');setAvailable([]);setRoom('');setAvailabilityBusy(false)
  }
  useEffect(()=>{
    let active=true
    setRateOptions([]);setRateId('');setRateEvidence('');setRateScope('');setRateState('idle')
    if(!bookingOpen||!room||!availabilityReady)return
    setRateState('loading')
    void readBackendPayload<Row[]>('hospitality-reservations/eligible-rates?room='+encodeURIComponent(room)+'&arrival='+encodeURIComponent(arrival)+'&departure='+encodeURIComponent(departure))
      .then(rows=>{if(active){setRateOptions(Array.isArray(rows)?rows:[]);setRateScope(bookingRateScope);setRateState('ready')}})
      .catch(()=>{if(active)setRateState('error')})
    return()=>{active=false}
  },[bookingOpen,bookingRateScope,availabilityReady,rateRevision])
  const propertyId = app.user.branchId
  const canCheckIn = ['receptionist', 'front office manager'].includes(roleKey(app.user)) && app.user.permissions.includes('hospitality.change_reservation')
  const openFolio = async (id: string) => {
    if (saving||busy||loadFailed||!loaded||!app.user.permissions.includes('hospitality.add_guestfolio')) return
    setSaving(true); setError(''); setSuccess('')
    try {
      await createBackendRecord('hospitality-folios/open', {reservation: id})
      setSuccess('Guest folio opened. No accommodation, POS charge or payment has been posted.')
      await load()
    } catch(e) {setError(errorMessage(e))}
    finally {setSaving(false)}
  }
  const changeBookingStatus = async (id: string, action: 'check-in' | 'cancel') => {
    if(saving||busy||loadFailed||!loaded||!canCheckIn)return
    setSaving(true); setError(''); setSuccess('')
    try {
      await runBackendAction('hospitality-reservations', id, action)
      setSuccess(action === 'check-in' ? 'Guest checked in; room marked occupied and guest folio opened where authorized. No charges have been posted.' : 'Reservation cancelled.')
      await load()
    } catch (e) { setError(errorMessage(e)) }
    finally { setSaving(false) }
  }

  const load = useCallback(async () => {
    setBusy(true); setError('');setLoadFailed(false)
    try {
      const [roomRows, bookingRows, guestRows, folioRows,typeRows,summaryRows] = await Promise.all([
        readBackendRecords('hospitality-rooms'), readBackendRecords('hospitality-reservations'), readBackendRecords('hospitality-guests').catch(()=>[] as Row[]), app.user.permissions.includes('hospitality.view_guestfolio') ? readBackendRecords('hospitality-folios') : Promise.resolve([] as Row[]),
        app.user.permissions.includes('hospitality.view_roomtype')?readBackendRecords('hospitality-room-types').catch(()=>[]):Promise.resolve([] as Row[]),
        canBilling?readBackendPayload<{folios:FolioBalance[];departures?:{statement?:FolioBalance}[];plans?:CalendarRate[]}>('hospitality-accommodation-billing').then(payload=>({balances:billingSummaries(payload),rates:Array.isArray(payload.plans)?payload.plans:[]})).catch(()=>({balances:[] as FolioBalance[],rates:[] as CalendarRate[]})):Promise.resolve({balances:[] as FolioBalance[],rates:[] as CalendarRate[]}),
      ])
      setTypes(typeRows.filter(row=>val(row.branch)===propertyId));setBalances(summaryRows.balances);setRates(summaryRows.rates);setRooms(roomRows.filter(row=>val(row.branch)===propertyId));setReservations(bookingRows.filter(row=>val(row.branch)===propertyId));setGuests(guestRows);setFolios(folioRows.filter(row=>val(row.branch)===propertyId));setLoaded(true)
    } catch (e) {setLoadFailed(true);setError('Unable to refresh confirmed property data. '+errorMessage(e)) }
    finally { setBusy(false) }
  }, [propertyId,canBilling])
  useEffect(() => { void load() }, [load])
  useEffect(()=>()=>{availabilityRequest.current++},[])

  const registerGuest = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!newGuestName.trim() || !canRegisterGuest || saving || busy || loadFailed || !loaded) return
    setSaving(true); setError(''); setSuccess('')
    try {
      const created = await createBackendRecord('hospitality-guests/register', {name: newGuestName.trim(), phone: normalizeContactPhone(newGuestPhone), nationality: newGuestNationality.trim()})
      if(!val(created.id)||!val(created.name))throw new Error('Guest registration response was incomplete. Search Guest Profiles before submitting again.')
      setRegisteredGuest(created);setGuests(previous=>[created,...previous.filter(row=>val(row.id)!==val(created.id))]);setGuest(val(created.id)); setNewGuestName(''); setNewGuestPhone(''); setNewGuestNationality('');setGuestFormOpen(false)
      setSuccess('Guest registered to your property. Verify identity before accepting a reservation.')
    } catch (e) { setError(errorMessage(e)) }
    finally { setSaving(false) }
  }
  const checkAvailability = useCallback(async () => {
    const dates=availabilityKey(arrival,departure)
    if (!dates) { setError('Departure must be after arrival.'); return }
    const request=++availabilityRequest.current
    setAvailabilityBusy(true);setError('');setVerifiedDates('');setAvailable([]);setRoom('')
    const current=()=>request===availabilityRequest.current&&dates===datesRef.current
    try {
      const result = await readBackendPayload('hospitality-reservations/availability?arrival=' + encodeURIComponent(arrival) + '&departure=' + encodeURIComponent(departure)) as unknown as Row[]
      if(current()){setAvailable(result);setVerifiedDates(dates);if(preferredRoom&&result.some(r=>val(r.id)===preferredRoom))setRoom(preferredRoom)}
    } catch (e) {if(current()){setAvailable([]);setError(errorMessage(e))}}
    finally {if(current())setAvailabilityBusy(false)}
  }, [arrival, departure,preferredRoom])
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canCreate || !propertyId || saving || busy || availabilityBusy || loadFailed || !loaded) return
    if (!guest.trim() || !room || !availabilityReady || !reference.trim() || !rateFormReady) {
      setError('Choose an available room and registered guest, and confirm the approved rate or resolve its availability.')
      return
    }
    if(!chosenRate&&!(await confirmAction('No approved fixed room rate covers these dates. Save as pending rate? Finance must confirm the contract before charges can be prepared.')))return
    setSaving(true); setError(''); setSuccess('')
    try {
      const created=await createBackendRecord('hospitality-reservations', {
        branch: propertyId, room, customer: guest.trim(), reference: reference.trim(),
        arrival_date: arrival, departure_date: departure, notes, adults:Number(adults),children:Number(children),
        ...(chosenRate?{rate_plan:rateId,rate_evidence:rateEvidence.trim(),expected_gross:chosenRate.gross,expected_tax_rate:chosenRate.tax_rate}:{}),
      })
      if(!val(created.id)||!val(created.reference))throw new Error('Reservation response was incomplete. Search the reservation register by reference before submitting again.')
      setReservations(previous=>[created,...previous.filter(row=>val(row.id)!==val(created.id))]);setRegisteredGuest(null)
      setSuccess(chosenRate?'Reservation saved with the agreed room rate. No charges have been posted.':'Reservation saved pending an agreed rate. Finance must confirm the rate before billing.')
      setReference(''); setGuest(''); setRoom(''); setNotes(''); setDeparture(''); setArrival(reportingToday()); setVerifiedDates(''); setAvailable([]);setBookingOpen(false);setPreferredRoom('');setFocusedReservation(val(created.id));setRegisterSearch('');setRegisterFilter('history');setRegisterPage(1);setAdults('1');setChildren('0');if(walkIn)setReviewId(val(created.id))
      await load()
    } catch (e) { setError(errorMessage(e)); setVerifiedDates('');setAvailable([]);setRoom('') }
    finally { setSaving(false) }
  }
  const roomsById=new Map(rooms.map(row=>[val(row.id),row]))
  const reservationGuests=reservationGuestRows(reservations,guests)
  const guestsById=new Map(reservationGuests.map(row=>[val(row.id),row]))
  const selectView=(next:ReservationView)=>{setRegisterFilter(next);setFocusedReservation('');setRegisterPage(1)}
  const startBooking=(quick:boolean,roomId='',selectedArrival?:string,selectedDeparture?:string)=>{
    setBookingOpen(true);setGuestFormOpen(false);setWalkIn(quick);setPreferredRoom(roomId);setReference(prev=>prev||generateRef('HTL-RSV'))
    availabilityRequest.current++;setAvailabilityBusy(false);setVerifiedDates('');setAvailable([]);setRoom('');if(quick){changeDate('arrival',reportingToday());setDeparture('')}
    if(!quick&&validCalendarDate(selectedArrival)&&validCalendarDate(selectedDeparture)&&selectedArrival>=reportingToday()&&selectedDeparture>selectedArrival){
      setArrival(selectedArrival);setDeparture(selectedDeparture);datesRef.current=availabilityKey(selectedArrival,selectedDeparture)
    }
    setError('');setSuccess('')
  }
  const closeBooking=async ()=>{
    if(saving)return
    if((guest||room||notes||newGuestName||newGuestPhone||newGuestNationality||departure)&&!(await confirmAction('Discard this unsaved reservation draft? Any separately registered guest remains registered.')))return
    availabilityRequest.current++;setAvailabilityBusy(false);setBookingOpen(false);setPreferredRoom('');setReference('');setGuest('');setRoom('');setNotes('');setAdults('1');setChildren('0');setDeparture('');setArrival(reportingToday());setAvailable([]);setVerifiedDates('');setNewGuestName('');setNewGuestPhone('');setNewGuestNationality('');setError('')
  }
  const focus=app.frontOfficeFocus
  useEffect(()=>{
    if(!focus||focus.route!=='front-desk-reservations')return
    const scope=[getSessionGeneration(),app.user.id,app.user.branchId,app.currentBranch].join('|')
    if(focus.scope===scope){
      if((focus.kind==='booking'||focus.kind==='walkin')&&canCreate)startBooking(focus.kind==='walkin'&&canCheckIn,focus.id,focus.arrival,focus.departure)
      if(focus.kind==='reservation'&&focus.id)setReviewId(focus.id)
    }
    app.consumeFrontOfficeFocus()
  },[focus])
  const jumpReservation=(id:string)=>{setReviewId(id);setError('');setSuccess('')}
  const openBilling=(id:string)=>app.navTo('accommodation-billing','Accommodation Billing',{kind:'folio',id})
  const folioFor=(row:Row)=>folios.find(f=>val(f.reservation)===val(row.id))
  const matching=reservationsForView(reservations,registerFilter,date).filter(row=>(!focusedReservation||val(row.id)===focusedReservation)&&reservationMatches(row,'all',registerSearch,val(roomsById.get(val(row.room))?.number),guestLabel(guestsById.get(val(row.customer)))))
  const pages=Math.max(1,Math.ceil(matching.length/25))
  const currentPage=Math.min(registerPage,pages)
  const registerRows=matching.slice((currentPage-1)*25,currentPage*25)
  const ready=loaded&&!loadFailed
  const rateLabel=(row:Row)=>row.has_agreement?(row.agreed_rate!=null?'UGX '+Number(row.agreed_rate).toLocaleString('en-UG',{maximumFractionDigits:2})+' / night':'Agreed dated rate'):'Pending rate agreement'
  const checkInMessage=(row:Row)=>row.has_agreement?'Confirm guest identity and room readiness. The guest folio opens on check-in; no payment is posted.':'This reservation has no agreed rate. Finance must confirm the rate before room charges or checkout. Confirm guest identity and room readiness before continuing.'
  const reviewRecord=reservations.find(r=>val(r.id)===reviewId)
  if(guestMode&&canViewGuestLifecycle)return <GuestLifecycleWorkspace initialGuestId={guestMode.guestId} initialReservationId={guestMode.reservationId} onBack={()=>setGuestMode(null)} onReviewReservation={id=>{setGuestMode(null);jumpReservation(id)}}/>
  return <div className="hs-workspace axis-reception">
    <OperationalHeader area="Property management · Reception" title="Reservations Desk" description="Today’s guest movements and property room status." icon="hotel" actions={<div className="hs-inline-actions">{canViewGuestLifecycle&&<button type="button" className="hs-button" disabled={saving} onClick={()=>setGuestMode({})}>Guest profiles</button>}{canCreate&&<><button className="hs-button hs-button-primary" onClick={()=>startBooking(false)}>+ New Reservation</button>{canCheckIn&&<button className="hs-button" onClick={()=>startBooking(true)}>Quick Walk-In</button>}</>}<button className="hs-button" disabled={busy||saving} onClick={()=>void load()}>Refresh</button></div>}/>
    {!bookingOpen&&!reviewId&&<><Notice message={error}/><Notice message={success} kind="success"/></>}
    <OperationMetrics rooms={rooms} reservations={reservations} date={date} roomReady={ready&&!busy} reservationReady={ready&&!busy} onView={v=>{selectView(v);setMovementView(v);setRoomView('status')}} onRooms={()=>{setRoomView('status');setMovementView('property');setReadyFocus(n=>Math.abs(n)+1)}} onAllRooms={()=>{setRoomView('status');setMovementView('property');setReadyFocus(n=>-Math.abs(n)-1)}}/>
    <FrontDeskPlanningNavigation view={roomView} onChange={setRoomView}/>
    {roomView==='status'&&<FrontDeskMovementCards onFolio={canBilling?f=>openBilling(val(f.id)):undefined} rooms={rooms} types={types} reservations={reservations} guests={reservationGuests} folios={folios} balances={busy?[]:balances} date={date} ready={ready&&!busy} view={movementView} onView={v=>{setMovementView(v);if(v!=='property')selectView(v)}} onReview={r=>jumpReservation(val(r.id))}/>}
    {roomView!=='status'&&<ReservationCalendar mode={roomView} rates={busy?[]:rates} folios={folios} balances={busy?[]:balances} onFolio={canBilling?f=>openBilling(val(f.id)):undefined} rooms={rooms} types={types} reservations={reservations} guests={reservationGuests} ready={ready} refreshing={busy||saving} today={date} onReview={r=>jumpReservation(val(r.id))} onBook={canCreate?(r,selectedArrival,selectedDeparture)=>startBooking(false,val(r.id),selectedArrival,selectedDeparture):undefined}/>}
    {roomView==='status'&&movementView==='property'&&<RoomStatusBoard sage date={date} rates={busy?[]:rates} folios={folios} balances={busy?[]:balances} readyFocus={readyFocus} rooms={rooms} types={types} reservations={reservations} guests={reservationGuests} ready={ready} refreshing={busy} failed={loadFailed} actions={r=><div className="axis-fo-drawer-actions">{canCreate&&roomState(r)==='ready'&&<button className="hs-button hs-button-primary" onClick={()=>startBooking(canCheckIn,val(r.id))}>{canCheckIn?'Walk-in for this room':'Reserve this room'}</button>}{reservations.find(x=>val(x.room)===val(r.id)&&['reserved','checked_in'].includes(x.status))&&<button className="hs-button" onClick={()=>jumpReservation(val(reservations.find(x=>val(x.room)===val(r.id)&&['reserved','checked_in'].includes(x.status))?.id))}>Review reservation</button>}</div>}/>}
    {bookingOpen&&<FrontOfficeDialog title={walkIn?'Quick walk-in':'New reservation'} subtitle="Confirm dates, guest and room before saving." wide busy={saving} onClose={closeBooking}
      footer={<><button className="hs-button" disabled={saving} onClick={closeBooking}>Cancel booking</button><button className="hs-button hs-button-primary" form="axis-fo-reservation-form" disabled={!canCreate || !propertyId || !availabilityReady || !room || !guest.trim() || !reference.trim() || !rateFormReady || saving || busy || loadFailed || !loaded} type="submit">{saving?'Saving…':'Save reservation'}</button></>}>
        <Notice message={error}/><Notice message={success} kind="success"/>{preferredRoom&&<p className="axis-fo-preferred-room">Preferred room {val(roomsById.get(preferredRoom)?.number)||'selected'}. Verify dates first; no room is guaranteed.</p>}
        <div className="axis-fo-popup-booking-grid"><div><section className="hs-panel"><div className="hs-panel-head"><h2>Check room availability</h2><span>Property-scoped</span></div>
        <div className="hs-panel-body">
          <div className="hs-fields">
            <label>Arrival date<input type="date" value={arrival} disabled={saving} onChange={e => changeDate('arrival',e.target.value)}/></label>
            <label>Departure date<input type="date" min={arrival} value={departure} disabled={saving} onChange={e => changeDate('departure',e.target.value)}/></label>
          </div>
          <button className="hs-button hs-button-primary" type="button" disabled={busy || saving || availabilityBusy || !arrival || !departure || departure <= arrival} onClick={() => void checkAvailability()}><Icon name="search" size={16}/> {availabilityBusy?'Checking…':'Check availability'}</button>
          {availabilityReady && <div className="hs-available"><strong>{available.length} available room{available.length === 1 ? '' : 's'}</strong>
            {available.length ? <div className="hs-room-chips">{available.map(r => <button type="button" className="hs-button" key={val(r.id)} aria-pressed={room===val(r.id)} disabled={!canCreate||saving} onClick={()=>setRoom(val(r.id))}>Room {val(r.number)}</button>)}</div> : <p>No eligible rooms found for these dates.</p>}</div>}
        </div>
        </section><section className="hs-panel"><div className="hs-panel-head"><h2>New guest?</h2><button type="button" className="hs-button" aria-expanded={guestFormOpen} disabled={!canRegisterGuest||saving} onClick={()=>setGuestFormOpen(v=>!v)}>{guestFormOpen?'Hide guest form':'+ Register guest'}</button></div>
        {guestFormOpen&&<form className="hs-panel-body hs-booking-form" onSubmit={e => void registerGuest(e)}>
          <label>Guest name<input required maxLength={200} disabled={!canRegisterGuest || saving} value={newGuestName} onChange={e => setNewGuestName(e.target.value)} placeholder="Full guest name"/></label>
          <label>Contact number<input type="tel" autoComplete="tel" maxLength={30} disabled={!canRegisterGuest || saving} value={newGuestPhone} onChange={e => setNewGuestPhone(e.target.value)} placeholder="0701234567 or +44…"/></label>
          <label>Nationality<input maxLength={100} disabled={!canRegisterGuest || saving} value={newGuestNationality} onChange={e=>setNewGuestNationality(e.target.value)} placeholder="As declared by guest (optional)"/></label>
          <button className="hs-button" type="submit" disabled={!canRegisterGuest || saving || busy || loadFailed || !loaded || !newGuestName.trim()}>Register guest</button>
        </form>}
        </section></div><section className="hs-panel"><div className="hs-panel-head"><h2>Reservation details</h2></div>
        <form id="axis-fo-reservation-form" className="hs-panel-body hs-booking-form" onSubmit={e => void submit(e)}>
          <label>Booking reference<input value={reference} required disabled={!canCreate || saving} onChange={e => setReference(e.target.value)} placeholder="RES-2026-001" maxLength={60}/></label>
          <PropertyGuestPicker label="Property guest" value={guest} selected={registeredGuest} disabled={!canCreate||saving} onChange={setGuest}/>
          <label>Available room<select aria-label="Available room" value={room} required disabled={!canCreate || !availabilityReady || saving} onChange={e => setRoom(e.target.value)}><option value="">Select a verified available room</option>{available.map(r => <option key={val(r.id)} value={val(r.id)}>Room {val(r.number)}</option>)}</select></label>
          <div className="hs-fields"><label>Adults<input type="number" min="1" max="255" value={adults} required disabled={saving} onChange={e=>setAdults(e.target.value)}/></label><label>Children<input type="number" min="0" max="255" value={children} required disabled={saving} onChange={e=>setChildren(e.target.value)}/></label></div>
          {room&&availabilityReady&&<section className="axis-booking-rate"><h3>Room rate & stay total</h3>
            {rateState==='loading'||rateScope!==bookingRateScope&&rateState!=='error'?<p>Loading approved rates…</p>:rateState==='error'?<><Notice message="Approved room rates could not be loaded. Retry before saving."/><button type="button" className="hs-button" onClick={()=>setRateRevision(n=>n+1)}>Retry rates</button></>:rateOptions.length?<><label>Approved room rate<select aria-label="Approved room rate" value={rateId} disabled={saving} required onChange={e=>{setRateId(e.target.value);setRateEvidence('')}}><option value="">Choose rate plan</option>{rateOptions.map(r=><option key={val(r.id)} value={val(r.id)}>{val(r.name)} · UGX {Number(r.gross).toLocaleString('en-UG')} / night</option>)}</select></label>
            {chosenRate&&<><div className="axis-booking-quote"><small>{val(chosenRate.nights)} night(s) · Tax included ({val(chosenRate.tax_rate)}%)</small><strong>UGX {Number(chosenRate.total).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})}</strong></div><label>Guest agreement evidence<textarea required minLength={12} maxLength={250} rows={2} value={rateEvidence} disabled={saving} onChange={e=>setRateEvidence(e.target.value)} placeholder="e.g. Guest confirmed quoted room and rate"/></label></>}</>:<Notice message="No approved fixed rate covers this stay. You may save pending Finance confirmation. For seasonal, corporate or package rates, use Reservations & Rates." kind="info"/>}
          </section>}
          <label>Booking notes<textarea rows={2} value={notes} disabled={!canCreate || saving} onChange={e => setNotes(e.target.value)} placeholder="Optional reservation notes"/></label>
          <Notice message="Check guest identity and dates. Saving a reservation records the guest and agreed rate, not a payment or check-in." kind="info"/>
          {!canCreate && <Notice message="Your role has read-only access to this register." kind="info"/>}
        </form>
      </section></div></FrontOfficeDialog>}
    {reviewId&&<FrontOfficeDialog title="Reservation details" subtitle={reviewRecord?val(reviewRecord.reference):undefined} busy={saving} onClose={()=>{setReviewId('');setError('');setSuccess('')}}>
       <Notice message={error}/><Notice message={success} kind="success"/>
       {!reviewRecord?<div className="hs-empty">{busy?'Loading reservation…':'Reservation unavailable for this property.'}</div>:<>
       <div className="hs-fields"><div><small>Guest</small><p>{guestLabel(guestsById.get(val(reviewRecord.customer)))}</p></div><div><small>Room / type</small><p>{val(roomsById.get(val(reviewRecord.room))?.number)||'Unassigned'} · {roomTypeLabel(roomsById.get(val(reviewRecord.room)),types)}</p></div><div><small>Arrival</small><p>{val(reviewRecord.arrival_date)}</p></div><div><small>Departure</small><p>{val(reviewRecord.departure_date)}</p></div><div><small>Status</small><p>{val(reviewRecord.status).replaceAll('_',' ')}</p></div><div><small>Accommodation rate</small><p>{rateLabel(reviewRecord)}</p></div><div><small>Posted balance / folio</small><p>{folioBalance(folioFor(reviewRecord),busy?[]:balances).label}</p></div></div>
       {!reviewRecord.has_agreement&&['reserved','checked_in'].includes(val(reviewRecord.status))&&<Notice kind="info" message="Finance must confirm the agreed rate before preparing accommodation charges. A zero posted balance is not proof that the stay is paid."/>}
       {canCheckIn&&reviewRecord.status==='reserved'&&val(reviewRecord.arrival_date)<date&&val(reviewRecord.departure_date)>date&&<Notice kind="info" message="This guest is arriving after the booked date. Review the contracted stay dates with Finance; a date exception may require reconciliation."/>}
       {canCheckIn&&reviewRecord.status==='reserved'&&<>{!reservationGuestRegistered(reviewRecord,guestsById)?<Notice message="Guest registration could not be confirmed at this property. Review Guest Profiles before check-in."/>:val(reviewRecord.arrival_date)>date?<Notice kind="info" message="Check-in becomes available on the scheduled arrival date."/>:val(reviewRecord.departure_date)<=date?<Notice message="The booking dates have elapsed. Review the reservation before check-in."/>:roomState(roomsById.get(val(reviewRecord.room))||{})!=='ready'?<Notice kind="info" message="The assigned room is not ready. Confirm a vacant clean or inspected room with Housekeeping."/>:null}</>}
       <div className="hs-inline-actions">
       {canViewGuestLifecycle&&<button type="button" className="hs-button" disabled={saving||busy} onClick={()=>{setGuestMode({guestId:val(reviewRecord.customer),reservationId:val(reviewRecord.id)});setReviewId('')}}>Guest profile & registration</button>}
       {canCheckIn&&reviewRecord.status==='reserved'&&<><button className="hs-button hs-button-primary" disabled={saving||busy||!ready||val(reviewRecord.arrival_date)>date||val(reviewRecord.departure_date)<=date||!reservationGuestRegistered(reviewRecord,guestsById)||roomState(roomsById.get(val(reviewRecord.room))||{})!=='ready'} onClick={async ()=>{if((await confirmAction(checkInMessage(reviewRecord))))void changeBookingStatus(val(reviewRecord.id),'check-in')}}>Check in</button><button className="hs-button" disabled={saving||busy||!ready} onClick={async ()=>{if((await confirmAction('Cancel this reservation and release its room allocation?')))void changeBookingStatus(val(reviewRecord.id),'cancel')}}>Cancel reservation</button></>}
       {reviewRecord.status==='checked_in'&&!folioFor(reviewRecord)&&app.user.permissions.includes('hospitality.add_guestfolio')&&<button className="hs-button" disabled={saving||busy||!ready} onClick={()=>void openFolio(val(reviewRecord.id))}>Open folio</button>}
       {reviewRecord.status==='checked_in'&&canBilling&&folioFor(reviewRecord)&&<button className="hs-button hs-button-primary" disabled={saving||busy||!ready} onClick={()=>openBilling(val(folioFor(reviewRecord)?.id))}>{val(reviewRecord.departure_date)<=date?'Review checkout':'View folio'}</button>}
       {reviewRecord.status==='checked_out'&&canBilling&&<button className="hs-button" onClick={()=>openBilling('')}>Completed statements</button>}
       </div></>}
    </FrontOfficeDialog>}
    <div className="axis-fo-register-full">
      <section className="hs-panel axis-reservation-register axis-fo-table" id="axis-fo-reception-register">
        <div className="hs-panel-head"><h2>Reservation register</h2><span>{ready?matching.length+' records':'Unavailable'}</span></div>
        <ReservationTabs rows={reservations} date={date} view={registerFilter} onChange={selectView} ready={ready&&!busy}/>
        {focusedReservation&&<div className="hs-panel-body"><button className="hs-button" onClick={()=>{setFocusedReservation('');setRegisterFilter('arrivals')}}>Clear selected reservation</button></div>}
        <div className="hs-panel-body axis-reception-filters"><label>Find reservation<input type="search" value={registerSearch} onChange={e=>{setRegisterSearch(e.target.value);setRegisterPage(1)}} placeholder="Reference, guest or room"/></label></div>
        <div className="hs-table-wrap" tabIndex={0} role="region" aria-label="Reservation register table"><table className="hs-table"><thead><tr><th>Reservation / guest</th><th>Room / type</th><th>Arrival</th><th>Departure</th><th>Nights</th><th>Status / room rate</th><th>Posted balance / folio</th><th>Action</th></tr></thead>
          <tbody>{registerRows.map(r => <tr key={val(r.id)}><td><button type="button" className="hs-link" onClick={()=>jumpReservation(val(r.id))}>{val(r.reference)}</button><small className="axis-reservation-guest">{guestLabel(guestsById.get(val(r.customer)))}</small></td><td><strong>{roomsById.get(val(r.room))?.number || 'Unassigned'}</strong><small className="axis-reservation-guest">{roomTypeLabel(roomsById.get(val(r.room)),types)}</small></td><td>{val(r.arrival_date)}</td><td>{val(r.departure_date)}</td><td>{stayNights(r)??'—'}</td><td><span className="hs-pill">{val(r.status).replaceAll('_',' ')}</span>{['reserved','checked_in'].includes(val(r.status))&&<small className="axis-reservation-guest">{rateLabel(r)}</small>}</td><td><span className="axis-fo-balance" data-tone={folioBalance(folioFor(r),busy?[]:balances).tone}>{folioBalance(folioFor(r),busy?[]:balances).label}</span><br/>{folios.some(f => val(f.reservation) === val(r.id)) ? <span className="hs-pill">{val(folios.find(f=>val(f.reservation)===val(r.id))?.status)||'Folio exists'}</span> : r.status === 'checked_in' && app.user.permissions.includes('hospitality.add_guestfolio') ? <button type="button" className="hs-button" disabled={saving||busy||!ready} onClick={() => void openFolio(val(r.id))}>Open folio</button> : '—'}</td><td>{canCheckIn && r.status === 'reserved' && <div className="hs-inline-actions"><ConfirmTransaction className="hs-button" title="Confirm check-in" description={checkInMessage(r)} confirmLabel="Check in guest" disabled={saving||busy||!ready||val(r.arrival_date)>date||val(r.departure_date)<=date||!reservationGuestRegistered(r,guestsById)||roomState(roomsById.get(val(r.room))||{})!=='ready'} onConfirm={() => changeBookingStatus(val(r.id), 'check-in')}>Check in</ConfirmTransaction><ConfirmTransaction className="hs-button" title="Cancel reservation?" description="This will release the room allocation for this reservation." confirmLabel="Cancel reservation" disabled={saving||busy||!ready} onConfirm={() => changeBookingStatus(val(r.id), 'cancel')}>Cancel</ConfirmTransaction></div>}{r.status==='checked_in'&&canBilling&&folioFor(r)&&<button className="hs-button" disabled={busy||saving||!ready} onClick={()=>openBilling(val(folioFor(r)?.id))}>{val(r.departure_date)<=date?'Review checkout':'View folio'}</button>}{r.status==='checked_out'&&canBilling&&<button className="hs-button" onClick={()=>openBilling('')}>Completed statements</button>}</td></tr>)}</tbody>
        </table>{busy&&!loaded?<div className="hs-empty" role="status">Loading reservations…</div>:loadFailed?<div className="hs-empty" role="status">Reservation records unavailable. Refresh to try again.</div>:ready&&!matching.length?<div className="hs-empty">No reservations match this view. Choose another status or search.</div>:null}</div>
        <div className="axis-audit-pager"><span>Page {currentPage} of {pages}</span><div className="hs-inline-actions"><button type="button" className="hs-button" disabled={currentPage<=1} onClick={()=>setRegisterPage(currentPage-1)}>Previous</button><button type="button" className="hs-button" disabled={currentPage>=pages} onClick={()=>setRegisterPage(currentPage+1)}>Next</button></div></div>
        {canAccessRoute(app.user,'accommodation-billing')&&<div className="hs-panel-body"><button type="button" className="hs-button" onClick={()=>app.navTo('accommodation-billing','Accommodation Billing')}>Accommodation billing & checkout</button></div>}
        <Notice message="Check-in and cancellation are controlled. Billing and scheduled checkout are handled in Accommodation Billing, subject to access and settlement checks." kind="info"/>
      </section>
    </div>
  </div>
}

type ProvisionalBill = {
  check: string; reference: string; outlet: string; table: string; as_of: string;
  status: 'provisional'; currency: string; draft_total: string; active_line_count: number;
  pax?:number|null; footer_note?:string; posting_date?:string; posting_date_locked?:boolean;
  cashier_session_open: boolean; settlement_enabled: boolean; notice: string; bill_fingerprint: string; discount_total?:string; extra_charge?:{code?:string;label?:string;amount?:string;tax?:string}; extra_charge_total?:string;
  momo_enabled?:boolean; electronic_evidence_enabled?: boolean; electronic_hold?: boolean; kitchen_hold?:boolean;
  lines: {item: string; quantity: string; unit_price: string; line_total: string}[];
  methods: {code: string; label: string; enabled: boolean}[];
}

type CashReceipt = {receipt_number:string; check:string; business_date:string; currency:string; gross:string; net:string; tax:string; tendered:string; change:string; journal_status:string; notice:string; status?:string; reversal_enabled?:boolean; reversal?:Row|null; item_returns_enabled?:boolean; returnable_lines?:Row[]; item_returns?:Row[]; pax?:number|null; footer_note?:string}
type TillSummary = {session:string; status:string; opening_float:string; cash_sales:string; cash_refunds?:string; cash_deposits?:string; expected_cash:string; counted_cash:string|null; variance:string|null; receipt_count:number; notice:string}

function printCashReceipt(receipt: CashReceipt,profile?:PrinterProfile) {
  const popup = window.open('', '_blank', 'width=480,height=650')
  if (!popup) throw new Error('Allow pop-ups to print the cash receipt.')
  popup.opener = null
  popup.document.title = 'Internal cash receipt'
  configurePrint(popup.document,profile)
  const heading = popup.document.createElement('h2')
  heading.textContent = 'INTERNAL CASH RECEIPT'
  popup.document.body.append(heading)
  for (const text of [receipt.receipt_number, receipt.business_date,
    'Total: UGX '+receipt.gross, 'Net: UGX '+receipt.net, 'Tax: UGX '+receipt.tax,
    'Cash received: UGX '+receipt.tendered, 'Change: UGX '+receipt.change, ...(receipt.reversal?.status==='paid'?['REFUNDED — '+val(receipt.reversal.reference)]:[]), receipt.notice, ...(receipt.pax?['Number of Pax: '+receipt.pax]:[]), ...(receipt.footer_note?[receipt.footer_note]:[])]) {
    const p = popup.document.createElement('p')
    p.textContent = text
    popup.document.body.append(p)
  }
  popup.focus(); popup.print()
}

function printProvisionalBill(bill: ProvisionalBill,profile?:PrinterProfile) {
  const popup = window.open('', '_blank', 'width=540,height=700')
  if (!popup) throw new Error('Allow pop-ups to print the provisional bill.')
  popup.opener = null
  popup.document.title = 'Provisional bill'
  configurePrint(popup.document,profile)
  const body = popup.document.body
  const heading = popup.document.createElement('h2')
  heading.textContent = 'PROVISIONAL BILL — NOT A RECEIPT'
  const detail = popup.document.createElement('p')
  detail.textContent = bill.outlet + ' · ' + bill.table + ' · ' + bill.reference + ' · Pax: ' + (bill.pax??'Not recorded') + ' · Posting date: ' + (bill.posting_date||'—')
  const timestamp = popup.document.createElement('p')
  timestamp.textContent = 'Snapshot: ' + new Date(bill.as_of).toLocaleString('en-UG')
  const table = popup.document.createElement('table')
  table.style.width = '100%'
  table.style.borderCollapse = 'collapse'
  for (const values of [['Item', 'Qty', 'Unit price', 'Total'], ...bill.lines.map(line => [line.item, line.quantity, line.unit_price, line.line_total]), ...(bill.extra_charge?.label?[[bill.extra_charge.label,'1',bill.extra_charge.amount||'',bill.extra_charge.amount||'']]:[])]) {
    const row = table.insertRow()
    for (const value of values) {
      const cell = row.insertCell()
      cell.textContent = value
      cell.style.padding = '6px'
      cell.style.borderBottom = '1px solid #aaa'
    }
  }
  const total = popup.document.createElement('h3')
  total.textContent = 'Draft total: ' + bill.currency + ' ' + bill.draft_total
  const notice = popup.document.createElement('p')
  notice.textContent = bill.notice
  body.append(heading, detail, timestamp, table, total, notice)
  if(bill.footer_note){const footer=popup.document.createElement("p");footer.textContent=bill.footer_note;body.append(footer)}
  popup.focus()
  popup.print()
}

function printKitchenTicket(ticket:Row,profile?:PrinterProfile){
  const popup=window.open('','_blank','width=480,height=650')
  if(!popup)throw new Error('Allow pop-ups to print kitchen tickets.')
  popup.opener=null
  popup.document.title='Kitchen Order Ticket copy'
  configurePrint(popup.document,profile)
  const doc=popup.document
  const h=doc.createElement('h2');h.textContent='KOT COPY — NOT A NEW ORDER';doc.body.append(h)
  const lines=Array.isArray(ticket.lines)?ticket.lines as Row[]:[]
  for(const content of [val(ticket.ticket_number),'Check: '+val(ticket.check_reference),'Table / room: '+val(ticket.table_reference),'Status at print: '+val(ticket.status),'Dispatched: '+val(ticket.created_at),'Operator: '+val(ticket.sent_by_name)]){
    const p=doc.createElement('p');p.textContent=content;doc.body.append(p)
  }
  for(const line of lines){
    const p=doc.createElement('p')
    const cancellation=line.cancellation as Row|null|undefined
    p.textContent=val(line.quantity)+' × '+val(line.item_name_snapshot)+(line.order_note?' — '+val(line.order_note):'')+(line.voided_at||ticket.status==='cancelled'?' — CANCELLED / DO NOT PREPARE':cancellation?.status==='pending'?' — CANCELLATION PENDING / HOLD':'')
    doc.body.append(p)
  }
  const caution=doc.createElement('p');caution.textContent='Check live KDS status before preparation. Printing does not dispatch an order.';doc.body.append(caution)
  popup.focus();popup.print()
}

export function BarPosWorkspace() {
  const app = useApp()
  const canCreate = app.user.permissions.includes('hospitality.add_poscheck')
  const [outlets, setOutlets] = useState<Row[]>([])
  const [checks, setChecks] = useState<Row[]>([])
  const [tables, setTables] = useState<Row[]>([])
  const [memberships, setMemberships] = useState<Row[]>([])
  const [reservations, setReservations] = useState<Row[]>([])
  const [outlet, setOutlet] = useState('')
  const [selectedTable, setSelectedTable] = useState('')
  const [tableFilter,setTableFilter]=useState<TableServiceState|''>('')
  const [tableSearch,setTableSearch]=useState(''),[checkSearch,setCheckSearch]=useState(''),[checkView,setCheckView]=useState<ServiceCheckView>('open')
  const [checkPage,setCheckPage]=useState(0)
  useEffect(()=>{setTableSearch('');setCheckSearch('');setCheckView('open');setCheckPage(0)},[outlet])

  const [floorLoaded,setFloorLoaded]=useState(false)
  const tableServiceLock=useRef(false)
  const [roomOptions,setRoomOptions]=useState<Row[]>([])
  const [roomFolio,setRoomFolio]=useState('')
  const [roomNote,setRoomNote]=useState('')
  const [roomRequest,setRoomRequest]=useState('')
  useEffect(()=>{setRoomOptions([]);setRoomFolio('');setRoomRequest('')},[outlet])
  const [membership, setMembership] = useState('')
  const [posReservation, setPosReservation] = useState('')
  const [tableRef, setTableRef] = useState('')
  const [reference, setReference] = useState('')
  const openingCheckLock=useRef(false)
  const openingCheckDraft=useRef<Row|null>(null)
  const [openingUncertain,setOpeningUncertain]=useState(false)
  const [posDialog,setPosDialog]=useState<'check'|'room'|null>(null)
  const [notes, setNotes] = useState('')
  const [selectedCheck, setSelectedCheck] = useState('')
  const [posPane,setPosPane]=useState<'selling'|'tabs'|'bill'|'settle'|'options'|'cashier'|'analytics'>('tabs')
  const [loadedCheck,setLoadedCheck]=useState('')
  const [loadedOutlet,setLoadedOutlet]=useState('')
  const [cashierSessions, setCashierSessions] = useState<Row[]>([])
  const [openingFloat, setOpeningFloat] = useState('0.00')
  const [menu, setMenu] = useState<Row[]>([])
  const [orderLines, setOrderLines] = useState<Row[]>([])
  const [tickets, setTickets] = useState<Row[]>([])
  const [selectedRecipe, setSelectedRecipe] = useState('')
  const [menuSearch, setMenuSearch] = useState('')
  const [menuCategory,setMenuCategory]=useState('')
  const [menuSub,setMenuSub]=useState('')
  const [menuRevision,setMenuRevision]=useState(0)
  const [customOrder,setCustomOrder]=useState(false)
  const [menuView,setMenuView]=useState<'grid'|'list'>('grid')
  const [kotFreshness,setKotFreshness]=useState<number|null>(null),[kotReadFailed,setKotReadFailed]=useState(false)
  const orderAnchor=useRef<HTMLElement>(null)
  const kotReadSeq=useRef(0)
  useEffect(()=>{setSelectedRecipe('');setOrderQuantity('1');setOrderNote('');setKotFreshness(null);setKotReadFailed(false);kotReadSeq.current++},[selectedCheck,outlet])

  const addLock=useRef(false)
  const pendingAdd=useRef<PendingDraft|null>(null)
  const [pendingDraft,setPendingDraft]=useState<PendingDraft|null>(null)
  const [draftUncertain,setDraftUncertain]=useState(false)
  const menuInput=useRef<HTMLInputElement>(null)
  const menuComposing=useRef(false)
  const orderContext=useRef({check:'',outlet:''})
  orderContext.current={check:selectedCheck,outlet}
  const clearPendingDraft=()=>{pendingAdd.current=null;setPendingDraft(null);setDraftUncertain(false)}
  useEffect(()=>{
    const guard=(event:Event)=>{if(pendingAdd.current||addLock.current||openingCheckDraft.current||openingCheckLock.current)event.preventDefault()}
    const unload=(event:BeforeUnloadEvent)=>{if(pendingAdd.current||addLock.current||openingCheckDraft.current||openingCheckLock.current){event.preventDefault();event.returnValue=''}}
    window.addEventListener('hotel:before-navigation',guard)
    window.addEventListener('beforeunload',unload)
    return()=>{window.removeEventListener('hotel:before-navigation',guard);window.removeEventListener('beforeunload',unload)}
  },[])
  const [billPreview, setBillPreview] = useState<ProvisionalBill | null>(null)
  const [billBusy, setBillBusy] = useState(false)
  const [billError, setBillError] = useState('')
  const [tenderMethod, setTenderMethod] = useState<'cash'|'electronic'|'mixed'>('cash')
  const [tenderAmount, setTenderAmount] = useState('')
  const [paymentReference, setPaymentReference] = useState('')
  const [electronicChannel, setElectronicChannel] = useState('mobile_money')
  const [accountOptions, setAccountOptions] = useState<Row[]>([])
  const [accountTarget, setAccountTarget] = useState('')
  const [accountReason,setAccountReason]=useState('')
  const [accountReview, setAccountReview] = useState<Row|null>(null)
  const [accountRecord, setAccountRecord] = useState<Row|null>(null)
  const [evidenceStatus, setEvidenceStatus] = useState<Row[]>([])
  const [momoPhone,setMomoPhone]=useState('')
  const [electronicReceipt,setElectronicReceipt]=useState<Row|null>(null)
  const [preflight, setPreflight] = useState<{check:string; method:string; bill_fingerprint:string; bill_total:string; tendered:string; change:string; settlement_enabled:boolean; blockers:string[]; notice:string} | null>(null)
  const [receipt, setReceipt] = useState<CashReceipt | null>(null)
  const [tillSummary, setTillSummary] = useState<TillSummary | null>(null)
  const [closingCount, setClosingCount] = useState('')
  const [depositOptions,setDepositOptions]=useState<Row[]>([])
  const [depositRows,setDepositRows]=useState<Row[]>([])
  const [depositBooking,setDepositBooking]=useState('')
  const [depositAmount,setDepositAmount]=useState('')
  const [depositNote,setDepositNote]=useState('')
  const [depositRequest,setDepositRequest]=useState('')
  const [closingNote, setClosingNote] = useState('')
  const [orderQuantity, setOrderQuantity] = useState('1')
  const [orderNote, setOrderNote] = useState('')
  const [pax,setPax]=useState('')
  const [adjustPax,setAdjustPax]=useState('')
  const [documentOptions,setDocumentOptions]=useState<DocumentOptions>({footer_note:'',kot_notes:[]})
  useEffect(()=>{let active=true;setDocumentOptions({footer_note:'',kot_notes:[]});if(outlet)void readBackendPayload('hospitality-pos-checks/document-options?outlet='+encodeURIComponent(outlet)).then(result=>{if(active)setDocumentOptions(result as unknown as DocumentOptions)}).catch(()=>{if(active)setDocumentOptions({footer_note:'',kot_notes:[]})});return()=>{active=false}},[outlet])
  const [busy, setBusy] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const propertyId = app.user.branchId
  const canAddLine = app.user.permissions.includes('hospitality.add_posorderline')
  const sellingReadBlocked=useRef(false)
  sellingReadBlocked.current=busy||saving||billBusy||Boolean(pendingDraft)||Boolean(posDialog)||Boolean(customOrder&&selectedRecipe)
  useEffect(()=>{
    if(posPane!=='selling'||!selectedCheck||loadedCheck!==selectedCheck)return
    let stopped=false,inFlight=false
    const refresh=async()=>{
      if(stopped||inFlight||sellingReadBlocked.current||document.visibilityState!=='visible')return
      const valid=captureSessionGuard(),seq=++kotReadSeq.current,check=selectedCheck,scope=outlet
      inFlight=true
      try{
        const rows=await readBackendPayload<Row[]>('hospitality-pos-checks/'+encodeURIComponent(check)+'/kitchen-tickets')
        if(!Array.isArray(rows))throw Error('Kitchen progress unavailable.')
        if(!stopped&&valid()&&seq===kotReadSeq.current&&!sellingReadBlocked.current&&orderContext.current.check===check&&orderContext.current.outlet===scope){setTickets(rows);setKotFreshness(Date.now());setKotReadFailed(false)}
      }catch{if(!stopped&&valid()&&seq===kotReadSeq.current&&!sellingReadBlocked.current)setKotReadFailed(true)}
      finally{inFlight=false}
    }
    const timer=window.setInterval(()=>void refresh(),15000)
    const onVisible=()=>void refresh()
    document.addEventListener('visibilitychange',onVisible)
    return()=>{stopped=true;window.clearInterval(timer);document.removeEventListener('visibilitychange',onVisible)}
  },[posPane,selectedCheck,loadedCheck,outlet])
  const canOpenSession = app.user.role.toLowerCase() === 'cashier' && app.user.permissions.includes('hospitality.add_cashiersession')
  const canVoidLine = app.user.role.toLowerCase() === 'bar supervisor' && app.user.permissions.includes('hospitality.change_posorderline')
  const canAdjustBill = app.user.role.toLowerCase()==='bar supervisor' && app.user.permissions.includes('hospitality.change_poscheck')
  const [adjustAction,setAdjustAction]=useState('split')
  const [adjustOpen,setAdjustOpen]=useState(false),[tillOpen,setTillOpen]=useState<'open'|'close'|null>(null)
  useEffect(()=>{setAdjustOpen(false);setTillOpen(null)},[selectedCheck,outlet])
  const [adjustLines,setAdjustLines]=useState<string[]>([])
  const [partialQuantities,setPartialQuantities]=useState<Record<string,string>>({})
  const [discountAmount,setDiscountAmount]=useState('')
  const [adjustTarget,setAdjustTarget]=useState('')
  const [adjustReason,setAdjustReason]=useState('')
  const [adjustWaiters,setAdjustWaiters]=useState<Row[]>([])
  const [extraCharges,setExtraCharges]=useState<Row[]>([])
  const [adjustHistory,setAdjustHistory]=useState<Row[]>([])
  useEffect(()=>{setAdjustLines([]);setPartialQuantities({});setDiscountAmount('');setAdjustTarget('');setAdjustReason('');setAdjustHistory([]);setAdjustWaiters([])},[selectedCheck,outlet])
  const load = useCallback(async () => {
    setBusy(true); setError('');setFloorLoaded(false)
    try {
      const [outletRows, checkRows, sessionRows, tableRows, memberRows, reservationRows] = await Promise.all([
        readBackendPayload('hospitality-pos-checks/outlets') as unknown as Promise<Row[]>,
        readBackendRecords('hospitality-pos-checks'),
        app.user.permissions.includes('hospitality.view_cashiersession') ? readBackendRecords('hospitality-cashier-sessions') : Promise.resolve([] as Row[]),
        readBackendPayload<Row[]>('hospitality-pos-tables/availability'),
        readBackendRecords('hospitality-pos-memberships'),
        readBackendRecords('hospitality-pos-reservations'),
      ])
      setOutlets(outletRows); setChecks(checkRows); setCashierSessions(sessionRows)
      setTables(tableRows);setFloorLoaded(true); setMemberships(memberRows); setReservations(reservationRows)
      setOutlet(current => outletRows.some(r => val(r.id) === current) ? current : val(outletRows[0]?.id))
    } catch (e) { setError(errorMessage(e)) }
    finally { setBusy(false) }
  }, [])
  useEffect(() => { void load() }, [load])
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canCreate || !propertyId || !outlet || openingCheckLock.current || saving || pendingAdd.current) return
    if(!openingCheckDraft.current&&selectedTable&&(!floorLoaded||tableServiceState(tables.find(t=>val(t.id)===selectedTable)||{})!=='available')){setError('Refresh and select an available or cleared table before opening a check.');return}
    openingCheckLock.current=true
    const retry=Boolean(openingCheckDraft.current)
    const payload=openingCheckDraft.current||{
      branch: propertyId, outlet, table: selectedTable || null, membership: membership || null,
      pos_reservation: posReservation || null, table_reference: tableRef,
      reference: reference.trim() || generateRef('POS'), notes, pax:pax?Number(pax):null,
    }
    openingCheckDraft.current=payload
    setReference(val(payload.reference));setSaving(true);setError('');setSuccess('')
    try {
      let check:Row|undefined
      if(retry){
        const rows=await readBackendRecords('hospitality-pos-checks')
        const found=rows.find(r=>val(r.reference)===val(payload.reference))
        if(found){
          const sameScope=val(found.branch)===val(payload.branch)&&val(found.outlet)===val(payload.outlet)
          const sameForm=['table','membership','pos_reservation','notes'].every(key=>val(found[key])===val(payload[key]))
            &&(!payload.table_reference||val(found.table_reference)===val(payload.table_reference))
            &&(payload.pax==null||val(found.pax)===val(payload.pax))
          if(!sameScope||!sameForm||(app.user.employeeId&&val(found.opened_by)!==app.user.employeeId))throw new Error('The existing reference differs from this check. Contact a supervisor; do not open a replacement.')
          check=found
        }
      }
      if(!check)check=await createBackendRecord('hospitality-pos-checks',payload)
      if(!val(check.id)||val(check.reference)!==val(payload.reference))throw new Error('Unexpected check confirmation.')
      openingCheckDraft.current=null;setOpeningUncertain(false)
      setSuccess(retry?'Original check '+val(check.reference)+' recovered. Verify its recorded status.':'Check ' + val(check.reference) + ' opened. No payment or inventory movement has been posted.')
      setReference(''); setTableRef(''); setSelectedTable(''); setMembership(''); setPosReservation(''); setNotes('');setPax('')
      await load();setSelectedCheck(val(check.id));setPosDialog(null);setPosPane(check.status==='settled'?'settle':'selling')
    } catch (e) {
      if(!retry&&e instanceof ApiHttpError&&[400,403,404,422].includes(e.status)){
        openingCheckDraft.current=null;setOpeningUncertain(false);setError(errorMessage(e))
      }else{
        setOpeningUncertain(true);setPosPane('tabs');setError('POS check opening not confirmed. Retry the original reference '+val(payload.reference)+'; do not open a replacement. '+errorMessage(e))
      }
    }
    finally { openingCheckLock.current=false;setSaving(false) }
  }
  useEffect(() => {
    setLoadedOutlet('');setMenu([]);setSelectedRecipe('');setMenuCategory('');setMenuSub('')
  },[outlet])
  useEffect(() => {
    if (!outlet) return
    let active = true
    void (async () => {
      try {
        const rows = await readBackendPayload('hospitality-pos-checks/menu?outlet=' + encodeURIComponent(outlet)) as unknown as Row[]
        if(active){setMenu(rows);setLoadedOutlet(outlet)}
      } catch(e) {if(active) {setMenu([]);setError(errorMessage(e))}}
    })()
    return () => {active=false}
  },[outlet,menuRevision])
  useEffect(()=>{
    if(!outlet)return
    const refresh=()=>{if(document.visibilityState==='visible'&&!addLock.current)setMenuRevision(n=>n+1)}
    window.addEventListener('focus',refresh)
    const timer=window.setInterval(refresh,30000)
    return()=>{window.removeEventListener('focus',refresh);window.clearInterval(timer)}
  },[outlet])
  useEffect(() => {
    setLoadedCheck('');setOrderLines([]);setTickets([])
    if (!selectedCheck) return
    let active=true
    void (async()=>{try {
      const [rows, ticketRows] = await Promise.all([
        readBackendPayload('hospitality-pos-checks/' + encodeURIComponent(selectedCheck) + '/lines') as unknown as Promise<Row[]>,
        readBackendPayload('hospitality-pos-checks/' + encodeURIComponent(selectedCheck) + '/kitchen-tickets') as unknown as Promise<Row[]>,
      ])
      if(active) {setOrderLines(rows);setTickets(ticketRows);setKotFreshness(Date.now());setKotReadFailed(false);setLoadedCheck(selectedCheck)}
    }catch(e){if(active) setError(errorMessage(e))}})()
    return ()=>{active=false}
  },[selectedCheck])
  const loadRooms = async () => {
    if(!outlet)return
    setSaving(true);setError('')
    try{setRoomOptions(await readBackendPayload('hospitality-pos-checks/room-service-rooms?outlet='+encodeURIComponent(outlet)) as unknown as Row[])}
    catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const openRoomService = async (event:FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if(!outlet||!roomFolio||!canCreate||saving)return
    const existing=roomOptions.find(row=>val(row.id)===roomFolio)
    if(existing?.open_check){setSelectedCheck(val(existing.open_check));setPosDialog(null);setPosPane('selling');return}
    const id=roomRequest||crypto.randomUUID()
    setRoomRequest(id);setSaving(true);setError('')
    try{
      const check=await createBackendRecord('hospitality-pos-checks/open-room-service',{outlet,folio:roomFolio,request_id:id,note:roomNote.trim()})
      await load();setSelectedCheck(val(check.id));setRoomRequest('');setRoomOptions([]);setRoomFolio('');setRoomNote('')
      setPosDialog(null);setPosPane('selling');setSuccess('Room service check opened. No charge posted yet.')
    }catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const refreshRoomOrder = async () => {
    kotReadSeq.current++
    if(!selectedCheck)return
    setSaving(true);setError('')
    try{
      const prefix='hospitality-pos-checks/'+encodeURIComponent(selectedCheck)
      const [lines,kots]=await Promise.all([readBackendPayload(prefix+'/lines'),readBackendPayload(prefix+'/kitchen-tickets')])
      setOrderLines(lines as unknown as Row[]);setTickets(kots as unknown as Row[]);setKotFreshness(Date.now());setKotReadFailed(false);await load()
    }catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const deliverRoomService = async () => {
    if(!selectedCheck||saving)return
    const note=(await promptAction('Confirm all ordered items were delivered to the occupied guest room. Record a note (8+ characters).'))
    if(!note||note.trim().length<8)return
    setSaving(true);setError('')
    try{await runBackendAction('hospitality-pos-checks',selectedCheck,'room-service-deliver',{note:note.trim()});setBillPreview(null);setPreflight(null);await load();setSuccess('Delivery recorded. Cashier can review the matching guest folio charge.')}
    catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const addOrderLine = async (recipeId:string,quantity:string,note:string,retry=false) => {
    if (!selectedCheck || loadedCheck!==selectedCheck || addLock.current || saving || billBusy) return
    const product=menu.find(row=>val(row.id)===recipeId)
    const existing=pendingAdd.current
    if(retry){
      if(!existing||existing.check!==selectedCheck||existing.outlet!==outlet||!canAddLine)return
    }else if(!canOrder||!product||!Number.isFinite(Number(quantity))||Number(quantity)<=0||existing)return
    const key=JSON.stringify([selectedCheck,recipeId,quantity,note.trim(),val(product?.price)])
    const reference=pendingAdd.current?.reference||generateRef('LINE')
    const draft:PendingDraft=existing||{key,reference,check:selectedCheck,outlet,recipe:recipeId,quantity,note:note.trim(),price:val(product?.price),name:val(product?.name)}
    pendingAdd.current=draft;setPendingDraft(draft);setDraftUncertain(false)
    addLock.current=true
    setSaving(true);setError('');setSuccess('')
    setBillPreview(null);setPreflight(null)
    const stillCurrent=()=>orderContext.current.check===draft.check&&orderContext.current.outlet===draft.outlet
    try {
      const row = await runBackendAction('hospitality-pos-checks', draft.check, 'add-line', {
        recipe:draft.recipe, quantity:draft.quantity, order_note:draft.note, client_reference:draft.reference, expected_price:draft.price,
      })
      if(!matchesPendingLine(row,draft))throw new Error('Unexpected order confirmation. Refresh or retry the original request.')
      if(!stillCurrent())return
      // The POST response is already server-confirmed. Do not wait for a second
      // network round trip to show this line. Reconcile the whole check next.
      setOrderLines(old=>mergeConfirmedLine(old,row))
      clearPendingDraft()
      setSuccess(val(row.item_name_snapshot)+' added. Draft only.')
      setOrderQuantity('1');setOrderNote('');setSelectedRecipe('');setMenuSearch('')
      try{
        const rows=await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(draft.check)+'/lines') as unknown as Row[]
        if(stillCurrent())setOrderLines(rows)
      }catch(e){
        if(stillCurrent()){setLoadedCheck('');setError('Item was confirmed, but the order refresh failed. Refresh before continuing. '+errorMessage(e))}
      }
    }catch(e){
      if(!stillCurrent())return
      // A first, definitive validation rejection is not an uncertain write.
      // After uncertainty, even a rejected retry cannot prove the earlier write
      // was absent, so retain the same reference and require reconciliation.
      if(!retry&&e instanceof ApiHttpError&&[400,403,404,422].includes(e.status)){
        clearPendingDraft();setError(errorMessage(e))
      }else{
        setDraftUncertain(true);setError('Order addition not confirmed. Retry the same request or refresh to find its exact reference. '+errorMessage(e))
      }
    }
    finally {addLock.current=false;setSaving(false);requestAnimationFrame(()=>menuInput.current?.focus({preventScroll:true}))}
  }
  const refreshSelling=async()=>{
    kotReadSeq.current++
    if(addLock.current||saving||billBusy)return
    await load()
    if(selectedCheck){
      const check=selectedCheck
      try{
        const prefix='hospitality-pos-checks/'+encodeURIComponent(check)
        const [rows,kots]=await Promise.all([readBackendPayload<Row[]>(prefix+'/lines'),readBackendPayload<Row[]>(prefix+'/kitchen-tickets')])
        if(orderContext.current.check!==check)return
        setOrderLines(rows);setTickets(kots);setKotFreshness(Date.now());setKotReadFailed(false);setLoadedCheck(check)
        const pending=pendingAdd.current
        if(pending&&pending.check===check&&rows.some(row=>matchesPendingLine(row,pending))){
          clearPendingDraft();setSuccess('Previously uncertain item located in the confirmed order.')
        }else if(pending)setError('The original addition is not confirmed. Retry its existing request reference; do not create another line.')
      }catch(e){setLoadedCheck('');setError(errorMessage(e))}
    }
    setMenuRevision(n=>n+1)
  }
  const voidLine = async (lineId: string) => {
    if (!selectedCheck || !canVoidLine) return
    const reason = (await promptAction('Enter the reason for voiding this draft item (at least 8 characters):'))
    if (reason === null) return
    if (reason.trim().length < 8) {setError('Provide a reason of at least 8 characters.');return}
    setSaving(true);setError('');setSuccess('')
    try {
      await runBackendAction('hospitality-pos-checks', selectedCheck, 'void-line', {line:lineId, reason:reason.trim()})
      setSuccess('Draft item voided with supervisor audit record.')
      setOrderLines(await readBackendPayload('hospitality-pos-checks/' + encodeURIComponent(selectedCheck) + '/lines') as unknown as Row[])
    }catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const openCashier = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canOpenSession || !outlet) return
    setSaving(true);setError('');setSuccess('')
    try {
      await createBackendRecord('hospitality-cashier-sessions/open', {outlet,opening_float:openingFloat})
      setTillOpen(null);setSuccess('Till session opened. No customer payment has been captured.')
      await load()
    } catch(e) {setError(errorMessage(e))}
    finally {setSaving(false)}
  }
  const printKotCopy=async(ticketId:string)=>{
    if(!selectedCheck||saving||billBusy)return
    // Open synchronously so a browser does not block the print window.
    // Fetch is not required here: use the currently loaded ticket snapshot,
    // visibly marked COPY, with timestamp/status and cancellation warnings.
    const ticket=tickets.find(row=>val(row.id)===ticketId&&val(row.pos_check)===selectedCheck)
    if(!ticket)return
    try{printKitchenTicket(ticket,documentOptions.printers?.kot)}catch(e){setError(errorMessage(e))}
  }
  const sendKot = async () => {
    kotReadSeq.current++
    if (!selectedCheck || loadedCheck!==selectedCheck || !canSendKot || saving || billBusy) return
    setSaving(true);setError('');setSuccess('')
    try {
      const ticket = await runBackendAction('hospitality-pos-checks', selectedCheck, 'send-kot')
      setSuccess('Kitchen Order Ticket ' + val(ticket.ticket_number) + ' sent to the chef.')
      const [rows, ticketRows] = await Promise.all([
        readBackendPayload('hospitality-pos-checks/' + encodeURIComponent(selectedCheck) + '/lines') as unknown as Promise<Row[]>,
        readBackendPayload('hospitality-pos-checks/' + encodeURIComponent(selectedCheck) + '/kitchen-tickets') as unknown as Promise<Row[]>,
      ])
      setOrderLines(rows);setTickets(ticketRows)
    } catch(e) {setError(errorMessage(e))}
    finally {setSaving(false)}
  }
  useEffect(() => {setBillPreview(null);setBillError('');setPreflight(null);setTenderAmount('');setPaymentReference('')}, [selectedCheck, outlet, orderLines])
  useEffect(() => {setPreflight(null)}, [tenderMethod, tenderAmount, paymentReference, electronicChannel])
  useEffect(() => {setEvidenceStatus([]);setAccountOptions([]);setAccountTarget('');setAccountReview(null);setAccountRecord(null)}, [selectedCheck, outlet])
  useEffect(() => {setAccountReview(null)}, [accountTarget,accountReason])
  const previewBill = async () => {
    if (!selectedCheck) return
    setBillBusy(true);setBillError('');setBillPreview(null)
    try {
      const result = await readBackendPayload('hospitality-pos-checks/' + encodeURIComponent(selectedCheck) + '/bill-preview') as unknown as ProvisionalBill
      setBillPreview(result)
    } catch(e) {setBillError(errorMessage(e))}
    finally {setBillBusy(false)}
  }
  const visibleBill = !pendingDraft && billPreview?.check === selectedCheck && checks.some(row => val(row.id) === selectedCheck && val(row.outlet) === outlet) ? billPreview : null
  const prepareSettlement = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!visibleBill || !canOpenSession || !visibleBill.cashier_session_open) return
    setBillBusy(true);setBillError('');setPreflight(null)
    try {
      const result = await runBackendAction('hospitality-pos-checks', visibleBill.check, 'settlement-preflight', {
        method:tenderMethod, amount:tenderAmount, reference:tenderMethod!=='cash'?paymentReference.trim():'',channel:electronicChannel,
        bill_fingerprint:visibleBill.bill_fingerprint,
      })
      setPreflight(result as unknown as NonNullable<typeof preflight>)
    } catch(e) {setBillError(errorMessage(e))}
    finally {setBillBusy(false)}
  }
  const requestKitchenCancellation = async (line:string) => {
    kotReadSeq.current++
    if (!selectedCheck||!canAdjustBill||billBusy||saving) return
    const reason=(await promptAction('Reason for cancelling the dispatched item (8+ characters)'))
    if(!reason||reason.trim().length<8)return
    setBillBusy(true);setBillError('')
    try{
      const bill=await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/bill-preview') as unknown as ProvisionalBill
      await runBackendAction('hospitality-pos-checks',selectedCheck,'request-kot-cancellation',{line,request_id:crypto.randomUUID(),reason:reason.trim(),bill_fingerprint:bill.bill_fingerprint})
      setSuccess('Cancellation requested. Chef must confirm before the bill changes.');setBillPreview(null);setPreflight(null);await load()
      setOrderLines(await readBackendRecords('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/lines'))
    }catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const loadAdjustmentOptions = async () => {
    if(!selectedCheck||!canAdjustBill)return
    setBillBusy(true);setBillError('')
    try{
      const options=await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/bill-operation-options') as unknown as {waiters:Row[];extra_charges:Row[]}
      setAdjustWaiters(options.waiters);setExtraCharges(options.extra_charges)
      setAdjustHistory(await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/bill-operation-history') as unknown as Row[])
    }catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const adjustBill = async () => {
    if(!visibleBill||!canAdjustBill||visibleBill.electronic_hold||adjustReason.trim().length<8||billBusy||saving)return
    if(!(await confirmAction('Apply this supervised draft bill adjustment? No money will be posted.')))return
    setBillBusy(true);setBillError('')
    try{
      const requestId=crypto.randomUUID()
      let destinationFingerprint=''
      if(adjustAction==='merge'){
        const other=await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(adjustTarget)+'/bill-preview') as unknown as ProvisionalBill
        destinationFingerprint=other.bill_fingerprint
      }
      const row=await runBackendAction('hospitality-pos-checks',visibleBill.check,'bill-operation',{
        action:adjustAction,request_id:requestId,bill_fingerprint:visibleBill.bill_fingerprint,
        reason:adjustReason.trim(),target:adjustAction==='extra_charge'?null:adjustTarget||null,lines:adjustAction==='split'?adjustLines:[],
        charge_code:adjustAction==='extra_charge'?adjustTarget:null,
        destination_fingerprint:destinationFingerprint||null,
        partial_quantities:adjustAction==='split'?Object.fromEntries(adjustLines.filter(id=>partialQuantities[id]?.trim()).map(id=>[id,partialQuantities[id]])):{},
        discount_amount:adjustAction==='discount'?discountAmount:null,
        pax:adjustAction==='set_pax'?Number(adjustPax):null,
      })
      setSuccess('Bill operation recorded: '+val(row.action));setAdjustOpen(false);setBillPreview(null);setPreflight(null)
      setAdjustLines([]);setPartialQuantities({});setDiscountAmount('');setAdjustReason('');setAdjustTarget('')
      await load()
      setSelectedCheck('')
    }catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const loadAccountTargets = async () => {
    if (!visibleBill || !canOpenSession) return
    setBillBusy(true);setBillError('');setAccountOptions([]);setAccountReview(null)
    try {setAccountOptions(await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(visibleBill.check)+'/account-targets') as unknown as Row[])}
    catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const accountAction = async (validateOnly:boolean) => {
    const target=accountOptions.find(row=>val(row.method)+':'+val(row.id)===accountTarget)
    if (!visibleBill || !target || !canOpenSession || billBusy || saving) return
    if (!validateOnly && (!accountReview || val(accountReview.check)!==visibleBill.check ||
      val(accountReview.bill_fingerprint)!==visibleBill.bill_fingerprint ||
      val(accountReview.target)!==val(target.id) || val(accountReview.method)!==val(target.method))) return
    if (!validateOnly && !(await confirmAction('Record an unpaid account charge and deduct stock? No payment will be recorded.'))) return
    setBillBusy(true);setBillError('')
    try {
      const row=await runBackendAction('hospitality-pos-checks',visibleBill.check,'account-charge',{
        method:val(target.method),target:val(target.id),bill_fingerprint:visibleBill.bill_fingerprint,validate_only:validateOnly,reason:accountReason.trim(),
      })
      if (validateOnly) setAccountReview(row)
      else {setAccountRecord(row);setAccountReview(null);setBillPreview(null);setSuccess('Account charge recorded. Outlet stock deducted; no payment collected.');setMenuRevision(n=>n+1);await load()}
    }catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const retrieveAccountCharge = async () => {
    if (!selectedCheck) return
    setBillBusy(true);setBillError('')
    try {setAccountRecord(await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/account-charge-record') as unknown as Row)}
    catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const refreshElectronicEvidence = async () => {
    if (!selectedCheck || !canOpenSession) return
    setBillBusy(true);setBillError('')
    try {setEvidenceStatus(await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/electronic-evidence-status') as unknown as Row[])}
    catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const submitElectronicEvidence = async () => {
    if (!visibleBill?.electronic_evidence_enabled || visibleBill.electronic_hold || tenderMethod==='cash' ||
       !preflight || preflight.method!==tenderMethod || preflight.check!==visibleBill.check ||
       preflight.bill_fingerprint!==visibleBill.bill_fingerprint || Number(preflight.tendered)!==Number(tenderAmount)) return
    if (!(await confirmAction('Submit externally reported payment evidence for Finance review? This does not settle the bill.'))) return
    setBillBusy(true);setBillError('')
    try {
      const row = await runBackendAction('hospitality-pos-checks',visibleBill.check,'electronic-evidence',{
        channel:electronicChannel,reference:paymentReference.trim(),amount:tenderAmount,bill_fingerprint:visibleBill.bill_fingerprint,mixed:tenderMethod==='mixed',
      })
      setEvidenceStatus([row]);setBillPreview(null);setPreflight(null)
      setSuccess('Electronic evidence recorded; do not collect another payment. Await Finance review.')
      await load()
    }catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const requestMomo=async()=>{
    if(!visibleBill?.momo_enabled||visibleBill.electronic_hold||visibleBill.kitchen_hold||billBusy||saving)return
    let payer:string
    try{payer=normalizeMomoPhone(momoPhone)}catch(e){setBillError(errorMessage(e));return}
    if(!(await confirmAction('Request exactly UGX '+visibleBill.draft_total+' from the entered phone? Confirm customer consent. Never ask for their PIN.')))return
    setBillBusy(true);setBillError('')
    try{
      const row=await runBackendAction('hospitality-pos-checks',visibleBill.check,'momo-request',{phone:payer,bill_fingerprint:visibleBill.bill_fingerprint,confirmed:true})
      setEvidenceStatus([row]);setMomoPhone('');setBillPreview(null);setPreflight(null);setSuccess('Request recorded. Check MTN status; do not collect again while pending or uncertain.');await load()
    }catch(e){setBillError(errorMessage(e))}finally{setBillBusy(false)}
  }
  const checkMomo=async(row:Row)=>{
    if(val(row.check)!==selectedCheck||billBusy||saving)return
    setBillBusy(true);setBillError('')
    try{
      const result=await runBackendAction('hospitality-pos-checks',selectedCheck,'momo-status',{attempt:val(row.provider_request)})
      setEvidenceStatus(old=>old.map(r=>r.id===row.id?result:r));setBillPreview(null);await load()
    }catch(e){setBillError(errorMessage(e))}finally{setBillBusy(false)}
  }
  const finishElectronic=async(row:Row)=>{
    if(val(row.check)!==selectedCheck||row.status!=='matched'||row.settlement_enabled!==true||billBusy||saving)return
    const cashDue=Number(row.cash_due||0)
    if(cashDue>0){if(!(await confirmAction('Confirm exact physical cash of UGX '+val(row.cash_due)+' has been received, in addition to the independently matched electronic amount. Do not collect funds twice.')))return}
    else if(!(await confirmAction('Record the independently matched electronic payment? This settles the bill and deducts stock. Do not collect funds again.')))return
    setBillBusy(true);setBillError('')
    try{
      const result=await runBackendAction('hospitality-pos-checks',selectedCheck,'settle-electronic',{evidence:val(row.id),bill_fingerprint:val(row.bill_fingerprint),cash_amount:val(row.cash_due||'0'),cash_confirmed:cashDue>0})
      setElectronicReceipt(result);setEvidenceStatus([]);setBillPreview(null);setPreflight(null);setMenuRevision(n=>n+1)
      setSuccess(cashDue>0?'Mixed payment recorded; exact cash portion added to till and stock deducted once. Finance journal awaits approval.':'Electronic receipt recorded to clearing; outlet stock deducted. Finance journal awaits approval.')
      await load()
    }catch(e){setBillError(errorMessage(e))}finally{setBillBusy(false)}
  }
  const retrieveElectronic=async()=>{
    if(!selectedCheck)return
    setBillBusy(true);setBillError('')
    try{setElectronicReceipt(await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/electronic-receipt') as unknown as Row)}
    catch(e){setBillError(errorMessage(e))}finally{setBillBusy(false)}
  }
  const printElectronic=(row:Row)=>{
    const popup=window.open('','_blank','width=500,height=720')
    if(!popup){setBillError('Allow pop-ups to print the electronic receipt.');return}
    popup.opener=null;popup.document.title='Internal electronic receipt'
    for(const content of ['Electronic receipt',val(row.receipt_number),val(row.business_date),val(row.channel)+' · '+val(row.reference),'Gross UGX '+val(row.gross),'Cash portion UGX '+val(row.cash_amount),'Electronic portion UGX '+val(row.electronic_amount),'Net UGX '+val(row.net),'Tax UGX '+val(row.tax),'Journal: '+val(row.journal_status),val(row.notice)]){
      const line=popup.document.createElement('p');line.textContent=content;popup.document.body.append(line)
    }
    popup.focus();popup.print()
  }
  const confirmCash = async () => {
    if (!visibleBill || !preflight?.settlement_enabled || tenderMethod !== 'cash' ||
      preflight.check !== visibleBill.check || preflight.bill_fingerprint !== visibleBill.bill_fingerprint ||
      Number(preflight.tendered)!==Number(tenderAmount) || billBusy || saving) return
    if (!(await confirmAction('Confirm actual cash received. This records a cash receipt and deducts stock.'))) return
    setBillBusy(true);setBillError('');setPreflight(null)
    try {
      const result = await runBackendAction('hospitality-pos-checks', visibleBill.check, 'settle-cash', {amount:tenderAmount,bill_fingerprint:visibleBill.bill_fingerprint})
      setReceipt(result as unknown as CashReceipt);setBillPreview(null);setTillSummary(null)
      setSuccess('Cash recorded and outlet stock deducted. The finance journal awaits independent approval.')
      setMenuRevision(n=>n+1)
      await load()
    } catch(e) {setBillError(errorMessage(e))}
    finally {setBillBusy(false)}
  }
  const cashReversalAction=async(action:'request-cash-reversal'|'record-cash-refund')=>{
    if(!receipt||receipt.check!==selectedCheck||billBusy||saving)return
    const payout=action==='record-cash-refund'
    const note=(await promptAction(payout?'Record the verified physical cash refund evidence (12+ characters). Do not pay twice.':'Reason for full cash-sale reversal (12+ characters)'))
    if(!note||note.trim().length<12)return
    if(payout&&!(await confirmAction('Confirm the authorized full cash amount was physically returned to the customer. This records the payout; do not pay again.')))return
    setBillBusy(true);setBillError('')
    try{
      const row=await runBackendAction('hospitality-pos-checks',selectedCheck,action,payout?{confirmed:true,note:note.trim()}:{reason:note.trim()})
      setReceipt(old=>old?{...old,reversal:row,status:row.status==='paid'?'refunded':old.status}:old)
      setTillSummary(null);setSuccess(payout?'Refund recorded; original receipt retained.':'Refund requested; await independent General Manager approval.')
    }catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const itemReturnAction=async(action:'request-item-return'|'record-item-refund',row:Row,disposition?:string)=>{
    if(!receipt||receipt.check!==selectedCheck||billBusy||saving)return
    const payout=action==='record-item-refund'
    const note=(await promptAction(payout?'Record physical payout evidence (12+ characters). Do not pay twice.':'Reason for returning the entire original line (12+ characters)'))
    if(!note||note.trim().length<12)return
    if(payout&&!(await confirmAction('Confirm physical cash of UGX '+val(row.amount)+' was returned. Do not pay twice.')))return
    setBillBusy(true);setBillError('')
    try{
      await runBackendAction('hospitality-pos-checks',selectedCheck,action,payout?{return_id:val(row.id),confirmed:true,note:note.trim()}:{snapshot:val(row.id),disposition,reason:note.trim()})
      setReceipt(await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/cash-receipt') as unknown as CashReceipt)
      setTillSummary(null);setSuccess(payout?'Item refund recorded; original stock consumption retained.':'Item return submitted for independent approval.')
    }catch(e){setBillError(errorMessage(e))}finally{setBillBusy(false)}
  }
  const retrieveReceipt = async () => {
    if (!selectedCheck) return
    setBillBusy(true);setBillError('')
    try {setReceipt(await readBackendPayload('hospitality-pos-checks/'+encodeURIComponent(selectedCheck)+'/cash-receipt') as unknown as CashReceipt)}
    catch(e){setBillError(errorMessage(e))}
    finally{setBillBusy(false)}
  }
  const activeTill = cashierSessions.find(row=>row.status==='open')
  const loadDeposits=async()=>{
    if(!activeTill)return
    setSaving(true);setError('')
    try{
      const prefix='hospitality-cashier-sessions/'+encodeURIComponent(val(activeTill.id))
      const [options,rows]=await Promise.all([readBackendPayload(prefix+'/deposit-options'),readBackendPayload(prefix+'/deposits')])
      setDepositOptions(options as unknown as Row[]);setDepositRows(rows as unknown as Row[])
    }catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const collectDeposit=async(event:FormEvent<HTMLFormElement>)=>{
    event.preventDefault()
    const target=depositOptions.find(row=>val(row.kind)+':'+val(row.id)===depositBooking)
    if(!activeTill||!target||saving||billBusy||Number(depositAmount)<=0||depositNote.trim().length<8)return
    if(!(await confirmAction('Confirm actual cash received as a reservation advance. Do not collect it again on retry.')))return
    const requestId=depositRequest||crypto.randomUUID()
    setDepositRequest(requestId);setSaving(true);setError('')
    try{
      const row=await runBackendAction('hospitality-cashier-sessions',val(activeTill.id),'collect-deposit',{kind:val(target.kind),booking:val(target.id),amount:depositAmount,note:depositNote.trim(),request_id:requestId,confirmed:true})
      setDepositRows(old=>[row,...old.filter(x=>val(x.id)!==val(row.id))]);setDepositAmount('');setDepositNote('');setDepositBooking('');setDepositRequest('');setTillSummary(null)
      setSuccess('Advance deposit recorded. Journal awaits independent approval.')
    }catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const printDeposit=(row:Row)=>{
    const popup=window.open('','_blank','width=480,height=650')
    if(!popup){setError('Allow pop-ups to print deposit receipts.');return}
    popup.opener=null;popup.document.title='Reservation deposit receipt'
    for(const value of ['INTERNAL RESERVATION DEPOSIT RECEIPT',val(row.reference),'Booking: '+val(row.booking),'Advance: UGX '+val(row.amount),val(row.business_date),val(row.notice)]){
      const p=popup.document.createElement('p');p.textContent=value;popup.document.body.append(p)
    }
    popup.focus();popup.print()
  }
  const viewTill = async (id:string) => {
    setSaving(true);setError('')
    try {setTillSummary(await readBackendPayload('hospitality-cashier-sessions/'+encodeURIComponent(id)+'/cash-summary') as unknown as TillSummary)}
    catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const closeTill = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!activeTill || !closingCount || saving || billBusy) return
    if (!(await confirmAction('Confirm the physical cash count and close your till?'))) return
    setSaving(true);setError('')
    try {
      await runBackendAction('hospitality-cashier-sessions',val(activeTill.id),'close',{closing_count:closingCount,note:closingNote.trim()})
      setTillSummary(await readBackendPayload('hospitality-cashier-sessions/'+encodeURIComponent(val(activeTill.id))+'/cash-summary') as unknown as TillSummary)
      setClosingCount('');setClosingNote('');setTillOpen(null);setBillPreview(null);setPreflight(null);setSuccess('Till closed. Review the recorded variance.')
      await load()
    } catch(e){setError(errorMessage(e))}
    finally{setSaving(false)}
  }
  const selectedChecks = checks.filter(r => !outlet || val(r.outlet) === outlet)
  const roomOrder=selectedChecks.find(row=>val(row.id)===selectedCheck&&Boolean(row.reservation))
  const canTableService=['waiter','bartender','bar supervisor'].includes(app.user.role.toLowerCase())&&app.user.permissions.includes('hospitality.change_poscheck')
  const tableServiceAction=async(id:string,action:'request-table-bill'|'clear-table')=>{
    if(!canTableService||!id||saving||billBusy||busy||pendingDraft||tableServiceLock.current)return
    if(action==='clear-table'&&!(await confirmAction('Confirm this settled table has been cleared for the next guests?')))return
    tableServiceLock.current=true;setSaving(true);setError('');setSuccess('')
    try{await runBackendAction('hospitality-pos-checks',id,action)
      setSuccess(action==='clear-table'?'Table cleared.':'Bill requested. Cashier can review the current check; no payment has been posted.')
      await load()
    }catch(e){setError(errorMessage(e))}
    finally{tableServiceLock.current=false;setSaving(false)}
  }
  const chooseTable = (table: Row) => {
    if(pendingAdd.current||addLock.current||!floorLoaded||busy||saving||billBusy)return
    const state=tableServiceState(table)
    const openId=openTableCheck(table)
    if(openId) {
      const open=selectedChecks.find(check=>val(check.id)===openId&&val(check.status)==='open')
      if(!open){setError('The open check is not in your current register. Refresh the floor plan before continuing.');return}
      setSelectedTable(val(table.id));setSelectedCheck(openId);setPosPane(canOpenSession&&state==='bill_requested'?'settle':'selling');return
    }
    if(state==='to_clear'){setSelectedTable('');setSelectedCheck('');setTableRef('');setPosPane('tabs');setError('Confirm the table has been cleared before seating the next guests.');return}
    if(state!=='available'||!canCreate)return
    setError('');setSuccess('');setReference('');setMembership('');setNotes('');setPax('');setPosDialog('check')
    setSelectedTable(val(table.id));setTableRef(val(table.code));setSelectedCheck('');setPosPane('tabs')
    const booking = reservations.find(row => val(row.table) === val(table.id) && val(row.status) === 'reserved')
    setPosReservation(booking ? val(booking.id) : '')
  }
  const closePosDialog=()=>{
    if(saving||billBusy||openingUncertain)return
    setPosDialog(null);setError('')
    if(posDialog==='check'){setSelectedTable('');setTableRef('');setPosReservation('');setReference('');setMembership('');setNotes('');setPax('')}
  }
  const startWalkIn=()=>{
    if(!canCreate||!outlet||busy||saving||billBusy||openingUncertain||pendingAdd.current||addLock.current)return
    setError('');setSuccess('');setSelectedCheck('');setSelectedTable('');setTableRef('');setPosReservation('');setReference('');setMembership('');setNotes('');setPax('');setPosDialog('check')
  }
  const startRoomService=()=>{
    if(!canCreate||!outlet||busy||saving||billBusy||openingUncertain||pendingAdd.current||addLock.current)return
    setError('');setSuccess('');setPosDialog('room');void loadRooms()
  }
  const outletTables = floorLoaded&&outlet?tables.filter(row => val(row.outlet) === outlet && row.is_active !== false):[]
  const floorCounts=tableServiceCounts(outletTables)
  const visibleTables=filterServiceTables(outletTables,tableFilter,tableSearch)
  const checkCounts={open:filterServiceChecks(selectedChecks,'open','').length,requested:filterServiceChecks(selectedChecks,'requested','').length,history:filterServiceChecks(selectedChecks,'history','').length,all:selectedChecks.length}
  const visibleChecks=filterServiceChecks(selectedChecks,checkView,checkSearch)
  const pageCount=Math.max(1,Math.ceil(visibleChecks.length/12)),safeCheckPage=Math.min(checkPage,pageCount-1)
  const checkRows=visibleChecks.slice(safeCheckPage*12,(safeCheckPage+1)*12)
  const orderStages=orderProgress(loadedCheck===selectedCheck?orderLines:[],tickets)

  const canSendKot = app.user.permissions.includes('hospitality.add_kitchenorderticket')
  const currentCheck=selectedChecks.find(row=>val(row.id)===selectedCheck&&val(row.outlet)===outlet)
  const readyCheck=Boolean(currentCheck&&loadedCheck===selectedCheck)
  const canOrder=!openingUncertain&&readyCheck&&currentCheck?.status==='open'&&!roomOrder?.room_service_delivered_at&&canAddLine&&loadedOutlet===outlet&&!saving&&!billBusy&&!pendingDraft
  const canDispatch=!openingUncertain&&readyCheck&&currentCheck?.status==='open'&&canSendKot&&!roomOrder?.room_service_delivered_at&&!saving&&!billBusy&&!pendingDraft&&orderLines.some(row=>!row.voided_at&&!row.kitchen_ticket)
  const menuCategories=Array.from(new Set(menu.map(row=>val(row.category)||'Uncategorized'))).sort()
  const menuSubcategories=Array.from(new Set(menu.filter(row=>!menuCategory||(val(row.category)||'Uncategorized')===menuCategory).map(menuSubcategory))).sort()
  const menuResults=loadedOutlet===outlet?menu.filter(row=>(!menuCategory||(val(row.category)||'Uncategorized')===menuCategory)&&(!menuSub||menuSubcategory(row)===menuSub)&&val(row.name).toLowerCase().includes(menuSearch.trim().toLowerCase())):[]
  const navigateBill=(pane:'bill'|'settle'|'options')=>{if(pendingAdd.current||addLock.current)return;setPosPane(pane);if(currentCheck?.status==='open'&&readyCheck)void previewBill()}
  useEffect(()=>{
    if(posPane==='selling'&&canOrder&&!document.querySelector('dialog[open]'))menuInput.current?.focus({preventScroll:true})
  },[posPane,canOrder])
  useEffect(()=>{
    const key=(event:KeyboardEvent)=>{
      if(event.key==='F2'&&posPane==='selling'&&canOrder&&!event.isComposing&&!event.ctrlKey&&!event.altKey&&!event.metaKey&&!document.querySelector('dialog[open]')){event.preventDefault();menuInput.current?.focus({preventScroll:true});menuInput.current?.select()}
    }
    window.addEventListener('keydown',key)
    return()=>window.removeEventListener('keydown',key)
  },[posPane,canOrder])
  return <div className="hs-workspace hs-selling-workspace">
    <PageHeader eyebrow="Food & beverage · Point of sale" title="POS"
      subtitle="Select a table, tap menu items and review the order." refresh={() => void refreshSelling()} busy={busy || saving || billBusy}/>
    <Notice message={error}/><Notice message={success} kind="success"/><Notice message={billError}/>
    <section className="hs-panel hs-selling-top">
      <div className="hs-selling-context">          <label>Assigned outlet<select value={outlet} disabled={busy || saving || billBusy || openingUncertain || Boolean(pendingDraft) || !outlets.length} onChange={e => {setOutlet(e.target.value);setTableFilter('');setPosPane('tabs');setLoadedOutlet('');setLoadedCheck('');setSelectedCheck('');setSelectedTable('');setTableRef('');setPosReservation('');setSelectedRecipe('');setMenuSearch('')}}><option value="">Choose an outlet</option>{outlets.map(r => <option key={val(r.id)} value={val(r.id)}>{val(r.name)}</option>)}</select></label>
        <label>Current check<select value={currentCheck?selectedCheck:''} disabled={saving||billBusy||busy||openingUncertain||Boolean(pendingDraft)||!outlet} onChange={e=>{setSelectedCheck(e.target.value);setPosPane(selectedChecks.find(row=>val(row.id)===e.target.value)?.status==='settled'?'settle':'selling')}}><option value="">Choose a check</option>{selectedChecks.filter(row=>val(row.outlet)===outlet).map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.table_reference)||'Walk-in'} · {val(row.reference)} · {val(row.status)}</option>)}</select></label>
        <div className="hs-selling-context-status"><span>{currentCheck?val(currentCheck.status):'No check selected'}</span><strong>{currentCheck?val(currentCheck.table_reference)||'Walk-in':'Select or open a tab'}</strong></div>
      </div>
      <nav className="hs-selling-actions" aria-label="POS selling actions">
        <button type="button" aria-pressed={posPane==='selling'} disabled={saving||billBusy||openingUncertain} onClick={()=>setPosPane('selling')}>SELL<span>Menu & current order</span></button>
        <button type="button" disabled={!canDispatch} onClick={()=>void sendKot()}>KOT<span>Dispatch to kitchen</span></button>
        <button type="button" aria-pressed={posPane==='bill'} disabled={openingUncertain||!readyCheck||currentCheck?.status!=='open'||saving||billBusy||Boolean(pendingDraft)} onClick={()=>navigateBill('bill')}>BILL<span>Review & print</span></button>
        <button type="button" aria-pressed={posPane==='tabs'} disabled={saving||billBusy||Boolean(pendingDraft)} onClick={()=>setPosPane('tabs')}>TABS<span>Tables & checks</span></button>
        {canOpenSession&&<button type="button" aria-pressed={posPane==='settle'} disabled={openingUncertain||!readyCheck||saving||billBusy||Boolean(pendingDraft)} onClick={()=>navigateBill('settle')}>SETTLE<span>Authorized settlement</span></button>}
        <button type="button" aria-pressed={posPane==='options'} disabled={openingUncertain||saving||billBusy||Boolean(pendingDraft)} onClick={()=>navigateBill('options')}>OPTIONS<span>Operations & reports</span></button>
      </nav>
    </section>
    <div hidden={posPane!=='tabs'} className="hs-selling-pane">
    <section className="hs-panel hs-pos-floor">
      <div className="hs-panel-head"><div><h2>Restaurant tables</h2><p className="axis-fb-hint">Select a table to open or resume its assigned check. Physical clearing is a service action, not a payment.</p></div><div className="axis-pos-dialog-actions">{canCreate&&<><button type="button" className="hs-button hs-button-primary" disabled={!outlet||busy||saving||billBusy||openingUncertain||Boolean(pendingDraft)} onClick={startWalkIn}><Icon name="add" size={16}/>Walk-in</button><button type="button" className="hs-button" disabled={!outlet||busy||saving||billBusy||openingUncertain||Boolean(pendingDraft)} onClick={startRoomService}>Room service</button></>}<button className="hs-button" type="button" disabled={busy||saving||billBusy||openingUncertain||Boolean(pendingDraft)} onClick={()=>void load()}><Icon name="refresh" size={16}/>Refresh tables</button></div></div>
      {floorLoaded&&outlet&&<div className="axis-floor-summary" aria-label="Table status filters">{(['available','occupied','bill_requested','to_clear'] as const).map(state=><button key={state} type="button" className={'axis-table-'+state} aria-pressed={tableFilter===state} onClick={()=>setTableFilter(old=>old===state?'':state)}><span><i/>{tableServiceLabel[state]}</span><strong>{floorCounts[state]}</strong></button>)}</div>}
      <div className="axis-pos-filterbar"><label>Find table<input value={tableSearch} onChange={e=>setTableSearch(e.target.value)} placeholder="Table number or name"/></label><button type="button" className="hs-button" onClick={()=>{setTableSearch('');setTableFilter('')}}>Clear table filters</button><small>{floorLoaded?visibleTables.length+' of '+outletTables.length+' tables':'Waiting for table status'}</small></div>
      <div className="hs-pos-table-grid" aria-busy={!floorLoaded||busy}>{visibleTables.map(table => {
        const openId=openTableCheck(table)
        const selected = selectedTable === val(table.id) || Boolean(openId&&selectedCheck===openId)
        return <RestaurantTableCard key={val(table.id)} table={table} selected={selected} disabled={!floorLoaded||busy||saving||billBusy||openingUncertain||Boolean(pendingDraft)||(!canCreate&&tableServiceState(table)==='available')} onSelect={()=>chooseTable(table)} onClear={canTableService&&tableServiceState(table)==='to_clear'&&table.clear_check?()=>void tableServiceAction(val(table.clear_check),'clear-table'):undefined}/>
      })}{!floorLoaded?<div className="hs-empty">Table status unavailable. Refresh before selecting a table.</div>:!visibleTables.length&&<div className="hs-empty">{outletTables.length?'No tables match the selected filters.':'No active tables for this outlet. A Bar Supervisor or F&B Manager can add them in POS management.'}</div>}</div>

    </section>

      {posDialog==='check'&&<FrontOfficeDialog title={selectedTable?'Open table check · '+tableRef:'Open walk-in check'} subtitle={val(outlets.find(row=>val(row.id)===outlet)?.name)||'Assigned outlet'} busy={saving||billBusy||openingUncertain} onClose={closePosDialog}
        footer={<><button className="hs-button" type="button" disabled={saving||billBusy||openingUncertain} onClick={closePosDialog}>Cancel</button><button form="axis-pos-open-check" className="hs-button hs-button-primary" disabled={!canCreate||!outlet||!propertyId||busy||saving||billBusy} type="submit"><Icon name="add" size={16}/>{saving?'Opening…':openingUncertain?'Recover original check':'Open POS check'}</button></>}>
        <Notice message={error}/>
        <form id="axis-pos-open-check" className="hs-booking-form" onSubmit={e => void submit(e)}>

          <label>Number of Pax<input type="number" min="1" max="255" step="1" value={pax} disabled={!canCreate||saving||openingUncertain} onChange={e=>setPax(e.target.value)} placeholder="Optional; booking party size used if available"/></label>
          <label>Check reference (optional)<input value={reference} maxLength={60} disabled={!canCreate || saving || openingUncertain} onChange={e => setReference(e.target.value)} placeholder="Generated when empty"/></label>
          <label>Table / walk-in reference<input value={tableRef} maxLength={30} readOnly={Boolean(selectedTable)} disabled={!canCreate || saving || openingUncertain} onChange={e => {setTableRef(e.target.value);setSelectedTable('');setPosReservation('')}} placeholder="Select a table above or enter Walk-in"/></label>
          <label>POS member (optional)<select value={membership} disabled={!canCreate || saving || openingUncertain} onChange={e => setMembership(e.target.value)}><option value="">Walk-in customer</option>{memberships.filter(row=>row.is_active!==false).map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.membership_number)} · {val(row.name)}</option>)}</select></label>
          <label>Restaurant reservation (optional)<select value={posReservation} disabled={!canCreate || saving || openingUncertain} onChange={e => {const id=e.target.value;setPosReservation(id);const booking=reservations.find(row=>val(row.id)===id);if(booking?.table){setSelectedTable(val(booking.table));setTableRef(val(booking.table_code))}}}><option value="">None</option>{reservations.filter(row=>val(row.outlet)===outlet&&val(row.status)==='reserved').map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.reference)} · {val(row.guest_name)}{row.table_code?` · ${val(row.table_code)}`:''}</option>)}</select></label>
          <label>Internal notes<textarea value={notes} rows={2} disabled={!canCreate || saving || openingUncertain} onChange={e => setNotes(e.target.value)}/></label>
        </form>
      </FrontOfficeDialog>}
      {posDialog==='room'&&<FrontOfficeDialog title="Room service" subtitle="Select an occupied room with an open guest folio." busy={saving||billBusy} onClose={closePosDialog}
        footer={<><button className="hs-button" type="button" disabled={saving||billBusy} onClick={closePosDialog}>Cancel</button><button form="axis-pos-open-room" className="hs-button hs-button-primary" type="submit" disabled={openingUncertain||!roomFolio||saving||billBusy}>{roomOptions.find(row=>val(row.id)===roomFolio)?.open_check?'Resume room order':'Open room service order'}</button></>}>
        <Notice message={error}/><button className="hs-button" type="button" disabled={openingUncertain||!outlet||saving} onClick={()=>void loadRooms()}>Refresh occupied rooms</button>
          <form id="axis-pos-open-room" className="hs-booking-form" onSubmit={e=>void openRoomService(e)}>
            <label>Occupied guest room<select value={roomFolio} disabled={saving} onChange={e=>{setRoomFolio(e.target.value);setRoomRequest('')}}><option value="">Choose room with open folio</option>{roomOptions.map(row=><option key={val(row.id)} value={val(row.id)}>Room {val(row.room)}{row.open_check?' · Open order':''}</option>)}</select></label>
            <label>Room service note<input maxLength={250} value={roomNote} onChange={e=>{setRoomNote(e.target.value);setRoomRequest('')}} disabled={saving}/></label>
          </form>
        <Notice message="Delivery confirmation does not post payment. Matching approved guest folio settlement remains required." kind="info"/>
      </FrontOfficeDialog>}
      {!canCreate&&<Notice message="This role can view assigned checks but cannot open new ones." kind="info"/>}
      {!outlets.length&&!busy&&<Notice message="No assigned outlets. Ask the system administrator to assign your employee to a bar or restaurant outlet." kind="info"/>}
      <section className="hs-panel">
        <div className="hs-panel-head"><div><h2>Check register</h2><p className="axis-fb-hint">Active orders first; settled and cancelled checks stay in history.</p></div><span>{busy?'Refreshing…':visibleChecks.length+' matches'}</span></div>
        <div className="axis-pos-filterbar"><nav className="axis-fb-tabs" aria-label="Check status filters">{([['open','Open orders'],['requested','Bill requested'],['history','History'],['all','All checks']] as const).map(([key,label])=><button key={key} type="button" aria-pressed={checkView===key} onClick={()=>{setCheckView(key);setCheckPage(0)}}>{label} <b>{checkCounts[key]}</b></button>)}</nav><label>Find check<input value={checkSearch} onChange={e=>{setCheckSearch(e.target.value);setCheckPage(0)}} placeholder="Reference or table"/></label></div>
        <div className="hs-table-wrap axis-pos-check-table"><table className="hs-table"><thead><tr><th>Reference / table</th><th>Outlet</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>{checkRows.map(r => <tr key={val(r.id)} className={selectedCheck===val(r.id) ? "hs-selected" : ""}><td data-label="Check"><strong>{val(r.reference)}</strong><small>{val(r.table_reference)||'Walk-in'}{r.pax?' · '+val(r.pax)+' guests':''}</small></td><td data-label="Outlet">{outlets.find(o => val(o.id) === val(r.outlet))?.name || '—'}</td><td data-label="Status"><span className="hs-pill" data-check-status={r.status==='open'&&r.bill_requested_at?'requested':val(r.status)}>{r.status==='open'&&r.bill_requested_at?'Bill requested':r.status==='open'?'Open order':r.status==='void'?'Voided':val(r.status).replace(/_/g,' ')}</span></td><td data-label="Action"><button type="button" className="hs-button" aria-label={(r.status==='open'?(canOpenSession&&r.bill_requested_at?'Review bill':'Open order'):'View check')+' '+val(r.reference)} disabled={saving||billBusy||busy||openingUncertain||Boolean(pendingDraft)} onClick={()=>{setSelectedCheck(val(r.id));setPosPane(r.status==='open'?(canOpenSession&&r.bill_requested_at?'settle':'selling'):'settle')}}>{r.status==='open'?(canOpenSession&&r.bill_requested_at?'Review bill':'Open order'):'View check'}<Icon name="chevron_right" size={15}/></button></td></tr>)}</tbody></table>{!busy&&!checkRows.length&&<div className="hs-empty">No checks match this view.</div>}</div>
        <div className="axis-pos-register-foot"><span>Page {safeCheckPage+1} of {pageCount}</span><div><button type="button" className="hs-button" disabled={safeCheckPage===0||busy} onClick={()=>setCheckPage(safeCheckPage-1)}>Previous</button> <button type="button" className="hs-button" disabled={safeCheckPage>=pageCount-1||busy} onClick={()=>setCheckPage(safeCheckPage+1)}>Next</button></div></div>

      </section>
    </div>
    <div hidden={posPane!=='selling'} className="hs-selling-pane">
      {!readyCheck&&<Notice message={selectedCheck?'Loading current order…':'Open or select an order in TABS first.'} kind="info"/>}
      <div className="hs-selling-grid">
        <section className="hs-panel"><div className="hs-panel-head"><div><h2>Published menu</h2><span>{menuResults.length} items · outlet stock estimate</span></div><div className="axis-fb-segment" aria-label="Selling menu display"><button type="button" aria-pressed={menuView==='grid'} onClick={()=>setMenuView('grid')}><Icon name="grid_view" size={16}/>Grid</button><button type="button" aria-pressed={menuView==='list'} onClick={()=>setMenuView('list')}><Icon name="view_list" size={16}/>List</button></div></div><div className="hs-panel-body">
          <form className="hs-selling-menu-form" onSubmit={e=>{e.preventDefault();if(customOrder&&selectedRecipe)void addOrderLine(selectedRecipe,orderQuantity,orderNote)}}>
            <label>Find menu item <span className="axis-pos-key">F2</span><input ref={menuInput} value={menuSearch} onChange={e => {setMenuSearch(e.target.value);setSelectedRecipe('')}} onCompositionStart={()=>{menuComposing.current=true}} onCompositionEnd={()=>{menuComposing.current=false}} onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();setMenuSearch('');setSelectedRecipe('')}if(e.key==='Enter'&&!e.nativeEvent.isComposing&&!menuComposing.current){e.preventDefault();const item=exactMenuItem(menuResults,menuSearch);if(item){if(customOrder){setError('');setSelectedRecipe(val(item.id));setOrderQuantity('1');setOrderNote('')}else void addOrderLine(val(item.id),'1','')}else setError('Enter requires one exact menu item name. Select a matching product instead.')}}} placeholder="Search published menu" disabled={!canOrder}/></label>
            {menuCategories.length>0&&<div className="hs-category-pills" aria-label="Menu categories">{['',...menuCategories].map(category=><button key={category||'all'} type="button" aria-pressed={menuCategory===category} disabled={saving||billBusy} onClick={()=>{setMenuCategory(category);setMenuSub('');setSelectedRecipe('')}}>{category||'All'}</button>)}</div>}
            {menuSubcategories.some(sub=>sub!=='No subcategory')&&<label>Subcategory<select value={menuSub} disabled={saving||billBusy} onChange={e=>{setMenuSub(e.target.value);setSelectedRecipe('')}}><option value="">All subcategories</option>{menuSubcategories.map(sub=><option key={sub}>{sub}</option>)}</select></label>}
            <label className="hs-custom-order-toggle"><input type="checkbox" checked={customOrder} disabled={saving||billBusy} onChange={e=>{setCustomOrder(e.target.checked);setSelectedRecipe('');setOrderQuantity('1');setOrderNote('')}}/> Custom quantity / kitchen note</label>
            <div className={'hs-selling-products'+(menuView==='list'?' axis-pos-menu-list':'')} aria-label="Published menu items">{menuResults.map(row=><button type="button" className="hs-selling-product" key={val(row.id)} aria-pressed={customOrder&&selectedRecipe===val(row.id)} disabled={!canOrder} onClick={()=>{if(customOrder){setError('');setSelectedRecipe(val(row.id));setOrderQuantity('1');setOrderNote('')}else void addOrderLine(val(row.id),'1','')}}><MenuItemPhoto item={row}/><small className="axis-fb-product-category">{val(row.category)}{val(row.subcategory)?' · '+val(row.subcategory):''}</small><strong>{val(row.name)}</strong><span className="hs-product-price">{Number(row.price).toLocaleString('en-UG',{maximumFractionDigits:2})} UGX</span><small className="hs-product-stock" style={{fontSize:11,lineHeight:1.3,color:val(row.stock_status)==='out_of_stock'?'var(--danger,#a33)':undefined}}>{val(row.stock_status)==='recipe_unavailable'?'Stock mapping unavailable':val(row.stock_status)==='stock_review'?'Stock requires review':val(row.available_servings)===''?'Stock unavailable':val(row.available_servings)==='0'?'0 full servings available':Number(row.available_servings).toLocaleString('en-UG')+' servings available'}</small></button>)}{!menuResults.length&&<p className="hs-empty">{loadedOutlet===outlet?'No matching published menu items.':'Choose an outlet or load its menu.'}</p>}</div>
            {!customOrder&&<p className="hs-selling-choice">Tap a menu item to add one serving. Availability is estimated from posted outlet stock, not reserved by draft orders. Final settlement validates all ingredients.</p>}
            {customOrder&&!selectedRecipe&&<p className="hs-selling-choice">Select an item to enter the quantity and kitchen instructions.</p>}
          </form>
          {readyCheck&&<button type="button" className="hs-button hs-button-primary axis-pos-jump" onClick={()=>orderAnchor.current?.scrollIntoView({block:'start',behavior:'instant'})}>View current order ({orderStages.total}) <Icon name="chevron_right" size={16}/></button>}
          {customOrder&&selectedRecipe&&!draftUncertain&&<FrontOfficeDialog title={'Customize '+val(menu.find(row=>val(row.id)===selectedRecipe)?.name)} subtitle={currentCheck?val(currentCheck.table_reference)||'Walk-in':'Selected check'} busy={saving||billBusy} onClose={()=>{if(!addLock.current){setSelectedRecipe('');setError('')}}}
            footer={<><button type="button" className="hs-button" disabled={saving||billBusy} onClick={()=>{setSelectedRecipe('');setError('')}}>Cancel</button><button type="submit" form="axis-pos-custom-item" className="hs-button hs-button-primary" disabled={!canOrder||!selectedRecipe||!menu.some(row=>val(row.id)===selectedRecipe)||!Number.isFinite(Number(orderQuantity))||Number(orderQuantity)<=0}>{saving?'Adding…':'Add draft order item'}</button></>}>
            <Notice message={error}/>
            <form id="axis-pos-custom-item" className="hs-custom-order-fields" onSubmit={e=>{e.preventDefault();void addOrderLine(selectedRecipe,orderQuantity,orderNote)}}>
              <p className="hs-selling-choice">Quantity, serving preferences and kitchen instructions. Extra-priced items must be selected from the published menu; a note does not change the price.</p>
              <label>Quantity<input type="number" step="0.0001" min="0.0001" required value={orderQuantity} onChange={e=>setOrderQuantity(e.target.value)} disabled={!canOrder}/></label>
              {!!documentOptions.kot_notes.length&&<label>Preset KOT Notes<select value="" disabled={!canOrder} onChange={e=>{if(e.target.value)setOrderNote(e.target.value)}}><option value="">Choose preset note</option>{documentOptions.kot_notes.map(note=><option key={note} value={note}>{note}</option>)}</select></label>}
              <label>Kitchen order note (optional)<textarea maxLength={250} rows={3} value={orderNote} disabled={!canOrder} onChange={e=>setOrderNote(e.target.value)} placeholder="e.g. no onions, well done, serve together"/></label>
            </form>
          </FrontOfficeDialog>}
        </div></section>
        <section ref={orderAnchor} className="hs-panel hs-current-order">
        <div className="hs-panel-head hs-panel-divider"><h2>Current Order</h2><span>{orderStages.total} active items</span></div>
        <div className="hs-panel-body">

          {roomOrder&&<div className="hs-panel-body"><h3>Room Service · {val(roomOrder.table_reference)}</h3><div className="axis-fb-service-steps" aria-label="Room service stages">{[['Order open',true],['Kitchen dispatched',orderLines.some(row=>!row.voided_at&&row.kitchen_ticket)],['Ready',orderLines.some(row=>!row.voided_at)&&orderLines.filter(row=>!row.voided_at).every(row=>row.kitchen_ticket&&tickets.some(t=>val(t.id)===val(row.kitchen_ticket)&&t.status==='ready'))],['Delivered',Boolean(roomOrder.room_service_delivered_at)],['Folio charged',roomOrder.status==='settled']].map(([label,done])=><span key={String(label)} data-done={Boolean(done)}><Icon name={done?'check_circle':'radio_button_unchecked'} size={15}/>{label}</span>)}</div><p>{roomOrder.room_service_delivered_at?`Delivered ${val(roomOrder.room_service_delivered_at).replace("T"," ").slice(0,16)}`:"Awaiting delivery"}</p><button className="hs-button" type="button" disabled={saving} onClick={()=>void refreshRoomOrder()}>Refresh KOT progress</button>{!roomOrder.room_service_delivered_at&&canCreate&&roomOrder.status==="open"&&<button className="hs-button hs-button-primary" type="button" disabled={saving} onClick={()=>void deliverRoomService()}>Confirm room delivery</button>}</div>}
          {readyCheck&&<><div className="axis-pos-order-progress" aria-label="Current order progress">{([['draft','Unsent'],['queued','In kitchen'],['ready','Ready'],['unknown','Unconfirmed']] as const).map(([key,label])=><div key={key}><small>{label}</small><strong>{orderStages[key]}</strong></div>)}</div><div className="axis-pos-kot-freshness"><small>{kotReadFailed?'Kitchen status refresh failed. Last results may be stale.':kotFreshness?'Kitchen status checked '+new Date(kotFreshness).toLocaleTimeString('en-UG',{hour:'2-digit',minute:'2-digit',timeZone:'Africa/Kampala'})+' · refreshes every 15s':'Kitchen status not yet available'}</small><button type="button" className="hs-button" disabled={saving||billBusy||busy||Boolean(pendingDraft)} onClick={()=>void refreshSelling()}>Refresh order</button></div></>}
          <div className="hs-order-list" aria-label="Current order lines">{pendingDraft&&pendingDraft.check===selectedCheck&&<article className="hs-order-item axis-pos-pending" role="status"><div className="hs-order-line-main"><strong>{pendingDraft.quantity} × {pendingDraft.name}</strong><b>{draftUncertain?'Unconfirmed':'Adding…'}</b></div><div className="hs-order-line-meta"><span>Not included in confirmed subtotal</span>{draftUncertain&&<button type="button" className="hs-button" disabled={saving||billBusy||!readyCheck} onClick={()=>void addOrderLine(pendingDraft.recipe,pendingDraft.quantity,pendingDraft.note,true)}>Retry original item</button>}</div></article>}{(readyCheck?orderLines:[]).map(line=>{const ticket=tickets.find(row=>val(row.id)===val(line.kitchen_ticket));const cancellation=line.cancellation as Row|null|undefined;return <article className={'hs-order-item'+(line.voided_at?' is-voided':'')} key={val(line.id)}><div className="hs-order-line-main"><strong>{val(line.quantity)} × {val(line.item_name_snapshot)}</strong><b>{Number(line.line_total||0).toLocaleString('en-UG',{maximumFractionDigits:2})}</b></div><div className="hs-order-line-meta"><span>UGX {val(line.unit_price_snapshot)} / serving{line.order_note?' · '+val(line.order_note):''}</span>{line.voided_at ? <span className="hs-pill">Voided — {val(line.void_reason)}</span> : ticket ? <><span className={`hs-pill hs-kot-${val(ticket.status)}`}>KOT · {val(ticket.status)}</span>{cancellation?.status==='pending'?<small>Awaiting chef review</small>:canAdjustBill&&['new','seen'].includes(val(ticket.status))&&<button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void requestKitchenCancellation(val(line.id))}>Request cancellation</button>}</> : canVoidLine ? <button className="hs-button" disabled={saving} type="button" onClick={() => void voidLine(val(line.id))}>Void</button> : <span className="hs-pill">Draft</span>}</div></article>})}{readyCheck&&!orderLines.length&&!pendingDraft&&<p className="hs-empty">No items yet. Select a product to begin.</p>}</div>
          <strong className="hs-order-total hs-menu-subtotal"><span>{currentCheck?val(currentCheck.table_reference)||'Walk-in':'No check selected'}</span>Menu subtotal: {(readyCheck?orderLines:[]).filter(row=>!row.voided_at).reduce((sum,row)=>sum+Number(row.line_total||0),0).toLocaleString('en-UG',{maximumFractionDigits:2})} UGX<small>Review bill for discounts and extra charges</small></strong>
          <div className="hs-inline-actions"><button type="button" className="hs-button hs-button-primary" disabled={!canDispatch} onClick={() => void sendKot()}><Icon name="restaurant" size={16}/> Send KOT to kitchen</button><button type="button" className="hs-button" disabled={!readyCheck||currentCheck?.status!=='open'||saving||billBusy||Boolean(pendingDraft)} onClick={()=>navigateBill('bill')}>Review / Print Bill</button>{canTableService&&readyCheck&&currentCheck?.table&&!currentCheck?.reservation&&currentCheck?.status==='open'&&<button type="button" className="hs-button hs-button-primary" disabled={saving||billBusy||Boolean(pendingDraft)||Boolean(currentCheck.bill_requested_at)||!orderLines.some(row=>!row.voided_at)} onClick={()=>void tableServiceAction(selectedCheck,'request-table-bill')}>{currentCheck.bill_requested_at?'Bill requested':'Request bill'}</button>}{(readyCheck?tickets:[]).map(ticket=><span key={val(ticket.id)}><span className={`hs-pill hs-kot-${val(ticket.status)}`}>{val(ticket.ticket_number)} · {val(ticket.status)}</span><button className="hs-button" type="button" disabled={saving||billBusy} onClick={()=>void printKotCopy(val(ticket.id))}>Print KOT copy</button></span>)}</div>
        </div>

        </section>
      </div>
    </div>
    <div hidden={!['bill','settle','options'].includes(posPane)} className="hs-selling-pane">
      {posPane==='options'&&<section className="hs-panel"><div className="hs-panel-head"><h2>Options</h2></div><div className="hs-selling-options hs-panel-body">
        <button type="button" className="hs-button" onClick={()=>setPosPane('tabs')}>Order List / Room Service</button>
        <button type="button" className="hs-button" onClick={()=>setPosPane('selling')}>Kitchen ticket status</button>
        {canOpenSession&&<button type="button" className="hs-button" onClick={()=>setPosPane('cashier')}>Deposits / Cashier Handover</button>}
        {canOpenSession&&<button type="button" className="hs-button" onClick={()=>navigateBill('settle')}>Returns / Reversed Sale</button>}
        <button type="button" className="hs-button" onClick={()=>setPosPane('analytics')}>Check analytics</button>
        {canAdjustBill&&readyCheck&&currentCheck?.status==='open'&&<>{[{key:'split',label:'Split / Transfer'},{key:'merge',label:'Merge bills'},{key:'discount',label:'Discounts'},{key:'extra_charge',label:'Extra Charge'},{key:'set_pax',label:'Number of Pax'}].map(op=><button type="button" className="hs-button" key={op.key} onClick={()=>{setAdjustAction(op.key);setAdjustTarget('');setAdjustLines([]);setPartialQuantities({});setDiscountAmount('');setAdjustReason('');setAdjustOpen(true);void previewBill()}}>{op.label}</button>)}</>}
      </div></section>}
      <section className="hs-panel">
        <div className="hs-panel-head hs-panel-divider"><h2>{posPane==='options'?'Bill Options':posPane==='settle'?'Settle Payment':'Bill Review'}</h2><span>Server-validated · authorized operations only</span></div>
        <div className="hs-panel-body">
          <button className="hs-button hs-button-primary" type="button" disabled={!readyCheck || currentCheck?.status!=='open' || billBusy || saving} onClick={() => void previewBill()}>{billBusy?'Loading bill…':'Review bill'}</button>
          <Notice message={billError}/>
          {visibleBill && <div>
            <div className="axis-pos-bill-overview"><div><small>Check / table</small><strong>{visibleBill.reference}</strong><span>{visibleBill.table} · {visibleBill.outlet}</span></div><div><small>Server-calculated amount due</small><strong>{visibleBill.currency} {Number(visibleBill.draft_total).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})}</strong><span>Provisional until settlement</span></div><div><small>Settlement readiness</small><strong>{visibleBill.electronic_hold?'Electronic review pending':visibleBill.kitchen_hold?'Kitchen review pending':visibleBill.posting_date_locked?'Business date closed':'Review required'}</strong><span>Validated before recording payment</span></div></div>
            <p>Number of Pax: {visibleBill.pax??"Not recorded"} · Posting Date: {visibleBill.posting_date||"—"} {visibleBill.posting_date_locked?"(closed)":""}</p>
            {visibleBill.footer_note&&<p>Footer Notes: {visibleBill.footer_note}</p>}
            {visibleBill.posting_date_locked&&<Notice message="This outlet business date is closed. New postings are prohibited." kind="info"/>}
            <div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Item</th><th>Quantity</th><th>Unit price</th><th>Total</th></tr></thead><tbody>{visibleBill.lines.map((line,index)=><tr key={index}><td>{line.item}</td><td>{line.quantity}</td><td>{line.unit_price}</td><td>{line.line_total}</td></tr>)}</tbody></table></div>
            {Number(visibleBill.discount_total||0)>0&&<p>Approved discount: UGX {visibleBill.discount_total}</p>}
            {visibleBill.extra_charge?.label&&<p>Extra Charge: {visibleBill.extra_charge.label} · UGX {visibleBill.extra_charge.amount} (tax included: {visibleBill.extra_charge.tax})</p>}
            <strong className="hs-order-total">{visibleBill.currency} {visibleBill.draft_total}</strong>
            <p>Snapshot: {new Date(visibleBill.as_of).toLocaleString('en-UG')}</p>
            <button type="button" className="hs-button" disabled={saving || billBusy || !visibleBill.active_line_count} onClick={() => {try {printProvisionalBill(visibleBill,documentOptions.printers?.bill)} catch(e){setBillError(errorMessage(e))}}}>Print provisional bill</button>
            {canOpenSession && <p>{visibleBill.cashier_session_open ? 'Your till is open for this outlet.' : 'No open till for this outlet.'}</p>}
            <div className="hs-inline-actions" aria-label="Planned settlement methods">{visibleBill.methods.map(method=><span key={method.code} className="hs-pill" data-payment-enabled={method.enabled}>{method.label} · {method.enabled?'Available':'Not yet validated'}</span>)}</div>
            <Notice message={visibleBill.notice} kind="info"/>
            {visibleBill.electronic_hold && <Notice message="Electronic evidence is awaiting resolution. Do not collect cash or change this bill." kind="info"/>}
            {visibleBill.kitchen_hold&&<Notice message="Kitchen cancellation pending. Wait for chef acknowledgement before settling or changing this bill." kind="info"/>}
            {posPane==='options'&&canAdjustBill&&!visibleBill.electronic_hold&&!visibleBill.kitchen_hold&&<button type="button" className="hs-button" disabled={saving||billBusy} onClick={()=>{setAdjustReason('');setAdjustOpen(true)}}>Open supervisor bill controls</button>}
            {posPane==='options'&&adjustOpen&&canAdjustBill&&!visibleBill.electronic_hold&&!visibleBill.kitchen_hold&&<FrontOfficeDialog title="Supervisor bill operations" subtitle={visibleBill.reference+' · '+visibleBill.table} busy={billBusy||saving} onClose={()=>{setAdjustOpen(false);setBillError('')}} footer={<><button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>{setAdjustOpen(false);setBillError('')}}>Cancel</button><button className="hs-button hs-button-primary" type="button" disabled={billBusy||saving||adjustReason.trim().length<8||(adjustAction==='split'&&!adjustLines.length)||(['merge','transfer_table','transfer_waiter','discount','extra_charge'].includes(adjustAction)&&!adjustTarget)||(adjustAction==='discount'&&Number(discountAmount)<=0)||(adjustAction==='set_pax'&&(!Number.isInteger(Number(adjustPax))||Number(adjustPax)<1||Number(adjustPax)>255))} onClick={()=>void adjustBill()}>Apply draft adjustment</button></>}><div className="hs-order-form">
              <Notice message={billError}/>

              <label>Operation<select aria-label="Operation" value={adjustAction} disabled={billBusy} onChange={e=>{setAdjustAction(e.target.value);setAdjustTarget('');setAdjustLines([]);setPartialQuantities({});setDiscountAmount('')}}>{['split','merge','transfer_table','transfer_waiter','cancel','discount','extra_charge','remove_charge','set_pax'].map(k=><option key={k} value={k}>{k.replace(/_/g,' ')}</option>)}</select></label>
              {adjustAction==='split'&&<fieldset className="axis-pos-split-lines"><legend>Select undispatched items; optional quantity to move</legend>{orderLines.filter(row=>!row.voided_at&&!row.kitchen_ticket).map(row=><div key={val(row.id)}><label><input type="checkbox" checked={adjustLines.includes(val(row.id))} onChange={e=>setAdjustLines(old=>e.target.checked?[...old,val(row.id)]:old.filter(id=>id!==val(row.id)))}/> {val(row.item_name_snapshot)} · {val(row.quantity)}</label>{adjustLines.includes(val(row.id))&&<label>Quantity to move<input type="number" min="0.0001" max={val(row.quantity)} step="0.0001" value={partialQuantities[val(row.id)]||''} placeholder="Whole item" onChange={e=>setPartialQuantities(old=>({...old,[val(row.id)]:e.target.value}))}/></label>}</div>)}</fieldset>}
              {adjustAction==='set_pax'&&<label>Number of Pax<input type="number" min="1" max="255" step="1" value={adjustPax} onChange={e=>setAdjustPax(e.target.value)} disabled={billBusy}/></label>}
              {adjustAction==='discount'&&<><label>Discount line<select value={adjustTarget} onChange={e=>setAdjustTarget(e.target.value)}><option value="">Select active line</option>{orderLines.filter(row=>!row.voided_at).map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.item_name_snapshot)} · UGX {val(row.line_total)}</option>)}</select></label><label>Additional discount (UGX)<input type="number" min="0.01" step="0.01" value={discountAmount} onChange={e=>setDiscountAmount(e.target.value)}/></label></>}
              {adjustAction==='extra_charge'&&<><button type="button" className="hs-button" disabled={billBusy} onClick={()=>void loadAdjustmentOptions()}>Load approved extra charges</button><label>Extra charge<select value={adjustTarget} onChange={e=>setAdjustTarget(e.target.value)}><option value="">Select approved fee</option>{extraCharges.map(row=><option key={val(row.code)} value={val(row.code)}>{val(row.label)} · UGX {val(row.amount)}</option>)}</select></label></>}
              {adjustAction==='remove_charge'&&<Notice message="Remove the existing charge with an audit reason before splitting, merging or cancelling the bill." kind="info"/>}
              {adjustAction==='merge'&&<label>Destination check<select value={adjustTarget} onChange={e=>setAdjustTarget(e.target.value)}><option value="">Select check</option>{selectedChecks.filter(row=>row.status==='open'&&val(row.id)!==selectedCheck).map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.reference)}</option>)}</select></label>}
              {adjustAction==='transfer_table'&&<label>Destination table<select value={adjustTarget} onChange={e=>setAdjustTarget(e.target.value)}><option value="">Select table</option>{tables.filter(row=>val(row.outlet)===outlet&&row.is_active!==false&&!selectedChecks.some(c=>c.status==='open'&&val(c.table)===val(row.id))).map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.code)}</option>)}</select></label>}
              {adjustAction==='transfer_waiter'&&<><button className="hs-button" type="button" disabled={billBusy} onClick={()=>void loadAdjustmentOptions()}>Load assigned operators</button><label>New operator<select value={adjustTarget} onChange={e=>setAdjustTarget(e.target.value)}><option value="">Select operator</option>{adjustWaiters.map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.name)}</option>)}</select></label></>}
              <label>Reason<input maxLength={250} value={adjustReason} disabled={billBusy} onChange={e=>setAdjustReason(e.target.value)}/></label>

              <Notice message="Only authorized draft adjustments. Dispatched items and financial records remain protected." kind="info"/>
            </div></FrontOfficeDialog>}
            {posPane==='settle'&&canOpenSession && visibleBill.cashier_session_open && !visibleBill.electronic_hold && !visibleBill.kitchen_hold && <div className="hs-order-form">
              <h3>Charge to an approved account</h3><p className="hs-selling-choice">Guest folio, company or other authorized account only. This records an unpaid charge, not cash received.</p><button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void loadAccountTargets()}>Load approved settlement accounts</button>
              {!!accountOptions.length && <><label>Account<select value={accountTarget} disabled={billBusy} onChange={e=>setAccountTarget(e.target.value)}><option value="">Choose approved account</option>{accountOptions.map(row=><option key={val(row.method)+':'+val(row.id)} value={val(row.method)+':'+val(row.id)}>{val(row.method).replace('_',' ')} · {val(row.label)}</option>)}</select></label>
              <label>Reason / reference (required for house use or complimentary)<input maxLength={250} value={accountReason} disabled={billBusy} onChange={e=>setAccountReason(e.target.value)}/></label>
              <button type="button" className="hs-button" disabled={billBusy||saving||!accountTarget} onClick={()=>void accountAction(true)}>Validate account charge</button></>}
              {accountReview && val(accountReview.check)===visibleBill.check && val(accountReview.bill_fingerprint)===visibleBill.bill_fingerprint && <><p>Validated menu value: UGX {val(accountReview.bill_total)}</p><button type="button" className="hs-button hs-button-primary" disabled={billBusy||saving} onClick={()=>void accountAction(false)}>Confirm account charge</button></>}
            </div>}
             {posPane==='settle'&&canOpenSession&&visibleBill.momo_enabled&&!visibleBill.electronic_hold&&!visibleBill.kitchen_hold&&<div className="hs-order-form"><h3>MTN MoMo request to pay</h3><p>Full bill only. Customer approves on their own phone. Never enter or request a PIN.</p><label>Customer mobile number<input type="tel" autoComplete="off" value={momoPhone} onChange={e=>setMomoPhone(e.target.value)} placeholder="07XXXXXXXX"/></label><button type="button" className="hs-button hs-button-primary" disabled={billBusy||saving||!momoPhone.trim()} onClick={()=>void requestMomo()}>Request MTN payment</button></div>}
            {posPane==='settle'&&canOpenSession && visibleBill.cashier_session_open && !visibleBill.electronic_hold && !visibleBill.kitchen_hold && <form className="hs-order-form" onSubmit={e=>void prepareSettlement(e)}>
              <h3>Payment validation</h3><div className="axis-pos-tender-choices" role="group" aria-label="Settlement validation">{([['cash','Cash','Record counted cash'],['electronic','Electronic','Requires verified reference'],['mixed','Cash + electronic','Validate both portions']] as const).map(([method,label,hint])=><button key={method} type="button" className="hs-button" aria-pressed={tenderMethod===method} disabled={billBusy||saving} onClick={()=>setTenderMethod(method)}><strong>{label}</strong><small>{hint}</small></button>)}</div>
              <label>{tenderMethod==='cash'?'Proposed cash tender':'Proposed electronic amount'}<input type="number" min="0.01" step="0.01" value={tenderAmount} disabled={billBusy} required onChange={e=>setTenderAmount(e.target.value)}/></label>
              {tenderMethod!=='cash' && <label>Payment channel<select value={electronicChannel} disabled={billBusy} onChange={e=>setElectronicChannel(e.target.value)}><option value="mobile_money">Mobile money</option><option value="card">Card</option><option value="bank_transfer">Bank transfer</option></select></label>}
              {tenderMethod!=='cash' && <label>Transaction reference<input value={paymentReference} maxLength={100} required disabled={billBusy} onChange={e=>setPaymentReference(e.target.value)}/></label>}
              <button className="hs-button hs-button-primary" type="submit" disabled={billBusy || saving || !tenderAmount || !visibleBill.active_line_count}>Validate settlement details</button>
            </form>}
            {posPane==='settle'&&preflight && preflight.check===visibleBill.check && preflight.bill_fingerprint===visibleBill.bill_fingerprint && <div className="axis-pos-preflight" aria-live="polite">
              <p>Bill: UGX {preflight.bill_total} · Proposed tender: UGX {preflight.tendered} · {tenderMethod==='mixed'?'Exact cash remainder: UGX '+(Number(preflight.bill_total)-Number(preflight.tendered)).toFixed(2):'Proposed change: UGX '+preflight.change}</p>
              <ul>{preflight.blockers.map(reason=><li key={reason}>{reason}</li>)}</ul>
              <Notice message={preflight.notice} kind="info"/>
              {visibleBill.electronic_evidence_enabled && !visibleBill.electronic_hold && preflight.method===tenderMethod && tenderMethod!=='cash' && <button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void submitElectronicEvidence()}>Submit evidence for Finance review</button>}
              {preflight.settlement_enabled && tenderMethod==='cash' && <button type="button" className="hs-button hs-button-primary" disabled={billBusy||saving} onClick={()=>void confirmCash()}>Confirm cash received</button>}
            </div>}
          </div>}
        </div>
        {canAdjustBill&&selectedCheck&&<div className="hs-panel-body"><button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void loadAdjustmentOptions()}>Review bill operation history</button>{adjustHistory.map(row=><p key={val(row.id)}>{val(row.action)} · {val(row.reason)} · {val(row.created_at)}</p>)}</div>}
        {canOpenSession && selectedCheck && <div className="hs-panel-body"><button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void refreshElectronicEvidence()}>Review electronic evidence status</button>{evidenceStatus.filter(row=>val(row.check)===selectedCheck).map(row=><div key={val(row.id)}><p>{val(row.channel)} · {val(row.reference)} · UGX {val(row.amount)} · {val(row.status)}. {Number(row.cash_due)>0&&'Exact cash remainder: UGX '+val(row.cash_due)+'. '}{val(row.notice)}</p>{row.provider_request&&<><p>MTN status: {val(row.provider_status)} · Phone ending {val(row.payer_hint)} · {val(row.provider_request)}</p>{!['successful','failed'].includes(val(row.provider_status))&&<button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void checkMomo(row)}>Verify MTN status</button>}{row.provider_status==='successful'&&row.status==='pending'&&<p>Provider verified. Await independent Finance review.</p>}</>}{row.status==='matched'&&row.settlement_enabled===true&&<button className="hs-button hs-button-primary" disabled={billBusy||saving} onClick={()=>void finishElectronic(row)} >{Number(row.cash_due)>0?'Confirm exact cash & settle mixed payment':'Record matched electronic settlement'}</button>}</div>)}</div>}
        {canOpenSession && selectedChecks.some(row=>val(row.id)===selectedCheck && row.status==='settled') && <div className="hs-panel-body"><button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void retrieveReceipt()}>Retrieve cash receipt</button> <button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void retrieveElectronic()}>Retrieve electronic receipt</button> <button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void retrieveAccountCharge()}>Retrieve account charge</button></div>}
        {electronicReceipt&&val(electronicReceipt.check)===selectedCheck&&<div className="hs-panel-body"><h3>{Number(electronicReceipt.cash_amount)>0?'Recorded mixed-payment receipt':'Recorded electronic receipt'}</h3><p>{val(electronicReceipt.receipt_number)} · {val(electronicReceipt.channel)} · UGX {val(electronicReceipt.gross)}</p><p>Cash: UGX {val(electronicReceipt.cash_amount)} · Electronic: UGX {val(electronicReceipt.electronic_amount)}</p><p>Provider reference: {val(electronicReceipt.reference)} · Finance journal: {val(electronicReceipt.journal_status)}</p><button className="hs-button" onClick={()=>printElectronic(electronicReceipt)}>Print internal electronic receipt</button><Notice message={val(electronicReceipt.notice)} kind="info"/></div>}
        {accountRecord && val(accountRecord.check)===selectedCheck && <div className="hs-panel-body"><h3>Recorded account charge</h3><p>{val(accountRecord.reference)} · {val(accountRecord.method)} · UGX {val(accountRecord.gross)}</p><Notice message={val(accountRecord.notice)} kind="info"/></div>}
        {receipt && receipt.check===selectedCheck && <div className="hs-panel-body">
          <h3>Recorded cash receipt</h3><p>{receipt.receipt_number}</p><p>Total: UGX {receipt.gross} · Change: UGX {receipt.change}</p><p>Finance journal: {receipt.journal_status}</p>
          <button type="button" className="hs-button" onClick={()=>{try{printCashReceipt(receipt,documentOptions.printers?.receipt)}catch(e){setBillError(errorMessage(e))}}}>Print internal cash receipt</button>
          {receipt.reversal&&<div><h4>Returns / Reversed Sale</h4><p>{val(receipt.reversal.reference)} · {val(receipt.reversal.status)} · UGX {val(receipt.reversal.amount)}</p><Notice message={val(receipt.reversal.notice)} kind="info"/>{receipt.reversal.status==='approved'&&receipt.reversal_enabled&&<button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void cashReversalAction('record-cash-refund')}>Record approved physical refund</button>}</div>}
          {!receipt.reversal&&!receipt.item_returns?.some(r=>['pending','approved','paid'].includes(val(r.status)))&&receipt.reversal_enabled&&receipt.journal_status==='posted'&&<button type="button" className="hs-button" disabled={billBusy||saving} onClick={()=>void cashReversalAction('request-cash-reversal')}>Returns / Reversed Sale — request full refund</button>}
          {receipt.item_returns_enabled&&receipt.journal_status==='posted'&&<div><h4>Item-level returns</h4><p>Entire original line only. Consumed, damaged or unrecovered items never re-enter stock.</p>{receipt.returnable_lines?.map(row=><div key={val(row.id)}><p>{val(row.name)} × {val(row.quantity)} · UGX {val(row.gross)}</p><div style={{display:'flex',gap:8,flexWrap:'wrap'}}>{(['consumed','damaged','not_recovered'] as const).map(disposition=><button className="hs-button" key={disposition} disabled={billBusy||saving} onClick={()=>void itemReturnAction('request-item-return',row,disposition)}>Return — {disposition.replace('_',' ')}</button>)}</div></div>)}</div>}
          {receipt.item_returns?.map(row=><div key={val(row.id)}><p>{val(row.item)} · {val(row.quantity)} · UGX {val(row.amount)} · {val(row.status)} · {val(row.disposition)}</p>{row.status==='approved'&&receipt.item_returns_enabled&&<button className="hs-button" disabled={billBusy||saving} onClick={()=>void itemReturnAction('record-item-refund',row)}>Record approved item refund</button>}</div>)}
          <Notice message={receipt.notice} kind="info"/>
        </div>}

      </section>
    </div>
    {canOpenSession&&<div hidden={posPane!=='cashier'} className="hs-selling-pane"><section className="hs-panel">
        {canOpenSession && <div className="hs-panel-head hs-panel-divider"><h2>Cashier till session</h2><span>Native cash pilot reconciliation</span></div>}
        {canOpenSession && <div className="hs-panel-body"><div className="axis-pos-till-overview"><div><small>Assigned outlet</small><strong>{val(outlets.find(row=>val(row.id)===(activeTill?val(activeTill.outlet):outlet))?.name)||'Choose outlet'}</strong></div><div><small>Cashier session</small><strong>{activeTill?'Till open':'No open till'}</strong></div><div className="hs-inline-actions">{!activeTill?<button type="button" className="hs-button hs-button-primary" disabled={saving||billBusy||!outlet} onClick={()=>{setError('');setTillOpen('open')}}>Open cashier session</button>:<button type="button" className="hs-button" disabled={saving||billBusy} onClick={()=>{setError('');setClosingCount('');setClosingNote('');setTillOpen('close');void viewTill(val(activeTill.id))}}>Count and close till</button>}</div></div></div>}
        {tillOpen==='open'&&canOpenSession&&!activeTill&&<FrontOfficeDialog title="Open cashier session" subtitle={val(outlets.find(row=>val(row.id)===outlet)?.name)} busy={saving||billBusy} onClose={()=>{setTillOpen(null);setError('')}} footer={<><button type="button" className="hs-button" disabled={saving||billBusy} onClick={()=>{setTillOpen(null);setError('')}}>Cancel</button><button form="axis-hotel-till-open" type="submit" className="hs-button hs-button-primary" disabled={saving||billBusy||!outlet||!openingFloat.trim()||Number(openingFloat)<0}>Open cashier session</button></>}>
          <Notice message={error}/><form id="axis-hotel-till-open" className="hs-order-form" onSubmit={e=>void openCashier(e)}><label>Opening cash float<input type="number" step="0.01" min="0" required value={openingFloat} onChange={e=>setOpeningFloat(e.target.value)} disabled={saving||billBusy}/></label><p>Record cash actually present at the start of the shift. Opening the till does not record a sale.</p></form>
        </FrontOfficeDialog>}
        {canOpenSession&&activeTill&&<div className="hs-panel-body"><h3>Deposits</h3><button type="button" className="hs-button" disabled={saving||billBusy} onClick={()=>void loadDeposits()}>Load reservation deposits</button>
          {!!depositOptions.length&&<form className="hs-order-form" onSubmit={e=>void collectDeposit(e)}>
            <label>Reservation<select value={depositBooking} disabled={saving} onChange={e=>{setDepositBooking(e.target.value);setDepositRequest('')}}><option value="">Select booking</option>{depositOptions.map(row=><option key={val(row.id)} value={val(row.kind)+':'+val(row.id)}>{val(row.kind)} · {val(row.label)} · unapplied UGX {val(row.unapplied)}</option>)}</select></label>
            <label>Cash advance (UGX)<input type="number" min="0.01" step="0.01" required value={depositAmount} disabled={saving} onChange={e=>{setDepositAmount(e.target.value);setDepositRequest('')}}/></label>
            <label>Deposit evidence<input maxLength={250} required value={depositNote} disabled={saving} onChange={e=>{setDepositNote(e.target.value);setDepositRequest('')}}/></label>
            <button className="hs-button hs-button-primary" disabled={saving||billBusy||!depositBooking||!depositAmount||depositNote.trim().length<8}>Record cash deposit</button>
          </form>}
          {depositRows.map(row=><div key={val(row.id)}><p>{val(row.reference)} · {val(row.booking)} · UGX {val(row.amount)} · {val(row.journal_status)}</p><button type="button" className="hs-button" onClick={()=>printDeposit(row)}>Print deposit receipt</button></div>)}
          <Notice message="Approved cash advances only. Deposits are liabilities, not sales revenue. Finance allocates posted advances to matching receivables." kind="info"/>
        </div>}
        {canOpenSession&&activeTill&&<div className="hs-panel-body"><button type="button" className="hs-button" disabled={saving||billBusy} onClick={()=>void viewTill(val(activeTill.id))}>Review till totals</button></div>}
        {tillOpen==='close'&&canOpenSession&&activeTill&&<FrontOfficeDialog title="Count and close till" subtitle={val(outlets.find(row=>val(row.id)===val(activeTill.outlet))?.name)||'Open cashier session · physical cash count'} busy={saving||billBusy} onClose={()=>{setTillOpen(null);setError('')}} footer={<><button type="button" className="hs-button" disabled={saving||billBusy} onClick={()=>{setTillOpen(null);setError('')}}>Cancel</button><button type="submit" form="axis-hotel-till-close" className="hs-button hs-button-primary" disabled={saving||billBusy||!closingCount||Number(closingCount)<0}>Close till</button></>}>
          <Notice message={error}/><form id="axis-hotel-till-close" className="hs-order-form" onSubmit={e=>void closeTill(e)}>
          {tillSummary?.session===val(activeTill.id)&&<div className="axis-pos-till-overview"><div><small>Expected cash (UGX)</small><strong>{tillSummary.expected_cash}</strong></div><div><small>Receipts</small><strong>{tillSummary.receipt_count}</strong></div></div>}
          <p>Enter the cash physically present, even if it differs from the system total.</p>
          <label>Physical cash count<input type="number" min="0" step="0.01" required value={closingCount} disabled={saving||billBusy} onChange={e=>setClosingCount(e.target.value)}/></label>
          <label>Variance explanation<textarea maxLength={250} value={closingNote} disabled={saving||billBusy} onChange={e=>setClosingNote(e.target.value)}/></label>
          </form></FrontOfficeDialog>}
        {canOpenSession && tillSummary && <div className="hs-panel-body"><h3>Till reconciliation</h3>
          <p>Opening float: UGX {tillSummary.opening_float} · Cash sales: UGX {tillSummary.cash_sales} · Cash refunds: UGX {tillSummary.cash_refunds||'0.00'} · Deposits: UGX {tillSummary.cash_deposits||'0.00'}</p>
          <p>Expected cash: UGX {tillSummary.expected_cash} · Receipts: {tillSummary.receipt_count}</p>
          {tillSummary.counted_cash!==null && <p>Counted: UGX {tillSummary.counted_cash} · Variance: UGX {tillSummary.variance}</p>}
          <Notice message={tillSummary.notice} kind="info"/>
        </div>}

    </section></div>}
    <div hidden={posPane!=='analytics'} className="hs-selling-pane">
      <div className="hs-stats"><Metric label="Assigned outlets" value={outlets.length}/><Metric label="Open checks" value={selectedChecks.filter(r => r.status === 'open').length}/><Metric label="Recorded checks" value={selectedChecks.length}/></div>
      <OverviewAnalytics title="Outlet check analytics" scope={String(app.user.id)+':'+outlet} ready={posPane==='analytics'&&!busy&&!error&&Boolean(outlet)} dateLabel="Check creation date" groups={[{label:'POS checks',rows:selectedChecks}]}/>
    </div>
  </div>
}

export function POSManagementWorkspace() {
  const app=useApp()
  return <ScopedPOSManagement key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'pos-operations-management')}/>
}
function ScopedPOSManagement() {
  const app = useApp()
  const canManage = ['bar supervisor', 'f&b manager'].includes(app.user.role.toLowerCase())
  const [outlets, setOutlets] = useState<Row[]>([])
  const [tables, setTables] = useState<Row[]>([])
  const [memberships, setMemberships] = useState<Row[]>([])
  const [reservations, setReservations] = useState<Row[]>([])
  const [outlet, setOutlet] = useState('')
  const [table, setTable] = useState({code:'', name:'', seats:'2', sort_order:'0'})
  const [editingTable,setEditingTable]=useState('')
  const [manageDialog,setManageDialog]=useState<'table'|'member'|'reservation'|null>(null)
  const [member, setMember] = useState({name:'', phone:'', email:'', membership_number:'', notes:''})
  const [reservation, setReservation] = useState({reference:'', table:'', membership:'', guest_name:'', guest_phone:'', booked_for:'', party_size:'2', notes:''})
  const [busy, setBusy] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const propertyId = app.user.branchId
  const load = useCallback(async () => {
    setBusy(true);setError('')
    try {
      const [outletRows, tableRows, memberRows, reservationRows] = await Promise.all([
        readBackendPayload('hospitality-pos-checks/outlets') as unknown as Promise<Row[]>,
        readBackendPayload<Row[]>('hospitality-pos-tables/availability'), readBackendRecords('hospitality-pos-memberships'), readBackendRecords('hospitality-pos-reservations'),
      ])
      setOutlets(outletRows);setTables(tableRows);setMemberships(memberRows);setReservations(reservationRows)
      setOutlet(current => outletRows.some(row=>val(row.id)===current) ? current : val(outletRows[0]?.id))
    } catch(e) {setError(errorMessage(e))}
    finally {setBusy(false)}
  }, [])
  useEffect(() => {void load()}, [load])
  const saveTable = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canManage || !propertyId || !outlet || (editingTable && !table.code.trim())) return
    setSaving(true);setError('');setSuccess('')
    try {
      if(editingTable){
        const existing=tables.find(row=>val(row.id)===editingTable)
        if(!existing||val(existing.outlet)!==outlet||tableServiceState(existing)!=='available'||!app.user.permissions.includes('hospitality.change_postable'))throw Error('Only an available table in the selected outlet can be edited.')
        await updateBackendRecord('hospitality-pos-tables',editingTable,{code:table.code.trim(),name:table.name.trim(),seats:table.seats,sort_order:table.sort_order})
      }else await createBackendRecord('hospitality-pos-tables', {branch:propertyId,outlet,code:table.code.trim(),name:table.name.trim(),seats:table.seats,sort_order:table.sort_order,is_active:true})
      setTable({code:'',name:'',seats:'2',sort_order:'0'});setEditingTable('');setManageDialog(null);setSuccess(editingTable?'POS table updated.':'POS table added to the selected outlet.');await load()
    } catch(e) {setError(errorMessage(e))}
    finally {setSaving(false)}
  }
  const saveMember = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!member.name.trim() || !member.membership_number.trim()) return
    setSaving(true);setError('');setSuccess('')
    try {
      await createBackendRecord('hospitality-pos-memberships/register', {...member,phone:normalizeContactPhone(member.phone),email:normalizeContactEmail(member.email)})
      setMember({name:'',phone:'',email:'',membership_number:'',notes:''});setManageDialog(null);setSuccess('POS membership registered.');await load()
    } catch(e) {setError(errorMessage(e))}
    finally {setSaving(false)}
  }
  const saveReservation = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!propertyId || !outlet || !reservation.guest_name.trim() || !reservation.booked_for) return
    setSaving(true);setError('');setSuccess('')
    try {
      await createBackendRecord('hospitality-pos-reservations', {
        branch:propertyId,outlet,table:reservation.table||null,membership:reservation.membership||null,
        reference:reservation.reference.trim()||generateRef('TBL'),guest_name:reservation.guest_name.trim(),guest_phone:normalizeContactPhone(reservation.guest_phone),
        booked_for:reservation.booked_for,party_size:reservation.party_size,notes:reservation.notes,
      })
      setReservation({reference:'',table:'',membership:'',guest_name:'',guest_phone:'',booked_for:'',party_size:'2',notes:''});setManageDialog(null);setSuccess('Restaurant reservation saved.');await load()
    } catch(e) {setError(errorMessage(e))}
    finally {setSaving(false)}
  }
  const closeManageDialog=()=>{if(saving)return;setManageDialog(null);setError('');setEditingTable('');setTable({code:'',name:'',seats:'2',sort_order:'0'});setMember({name:'',phone:'',email:'',membership_number:'',notes:''});setReservation({reference:'',table:'',membership:'',guest_name:'',guest_phone:'',booked_for:'',party_size:'2',notes:''})}
  const showManageDialog=(dialog:'table'|'member'|'reservation')=>{if(saving||busy)return;setError('');setSuccess('');setManageDialog(dialog)}
  const selectedTables = tables.filter(row=>!outlet||val(row.outlet)===outlet)
  return <div className="hs-workspace">
    <PageHeader eyebrow="Food & beverage · POS management" title="POS Membership, Reservations & Tables" subtitle="Maintain the POS master data that powers the table-first restaurant ordering flow." refresh={()=>void load()} busy={busy||saving}/>
    <Notice message={error}/><Notice message={success} kind="success"/>
    {manageDialog==='reservation'&&<FrontOfficeDialog title="New restaurant reservation" subtitle={val(outlets.find(row=>val(row.id)===outlet)?.name)} busy={saving} onClose={closeManageDialog} footer={<><button className="hs-button" type="button" disabled={saving} onClick={closeManageDialog}>Cancel</button><button form="axis-pos-reservation" type="submit" className="hs-button hs-button-primary" disabled={saving||!outlet||!reservation.guest_name.trim()||!reservation.booked_for}>Save reservation</button></>}><Notice message={error}/><form id="axis-pos-reservation" className="hs-booking-form" onSubmit={e=>void saveReservation(e)}>
      <label>Reference (optional)<input value={reservation.reference} maxLength={60} disabled={saving} onChange={e=>setReservation({...reservation,reference:e.target.value})} placeholder="Generated when empty"/></label><label>Guest name<input value={reservation.guest_name} maxLength={180} disabled={saving} onChange={e=>setReservation({...reservation,guest_name:e.target.value})}/></label><label>Phone<input type="tel" autoComplete="tel" value={reservation.guest_phone} maxLength={30} disabled={saving} onChange={e=>setReservation({...reservation,guest_phone:e.target.value})}/></label><label>Booked for<input type="datetime-local" value={reservation.booked_for} disabled={saving} onChange={e=>setReservation({...reservation,booked_for:e.target.value})}/></label><label>Party size<input type="number" min="1" max="255" value={reservation.party_size} disabled={saving} onChange={e=>setReservation({...reservation,party_size:e.target.value})}/></label><label>Table<select value={reservation.table} disabled={saving} onChange={e=>setReservation({...reservation,table:e.target.value})}><option value="">Allocate later</option>{selectedTables.map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.code)} · {val(row.seats)} seats</option>)}</select></label><label>Member<select value={reservation.membership} disabled={saving} onChange={e=>setReservation({...reservation,membership:e.target.value})}><option value="">Walk-in guest</option>{memberships.filter(row=>row.is_active!==false).map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.membership_number)} · {val(row.name)}</option>)}</select></label><label className="hs-pos-reservation-note">Notes<textarea rows={2} value={reservation.notes} disabled={saving} onChange={e=>setReservation({...reservation,notes:e.target.value})}/></label></form></FrontOfficeDialog>}
    {manageDialog==='member'&&<FrontOfficeDialog title="Register POS member" busy={saving} onClose={closeManageDialog} footer={<><button className="hs-button" type="button" disabled={saving} onClick={closeManageDialog}>Cancel</button><button form="axis-pos-member" type="submit" className="hs-button hs-button-primary" disabled={saving||!member.name.trim()||!member.membership_number.trim()}>Register member</button></>}><Notice message={error}/><form id="axis-pos-member" className="hs-booking-form" onSubmit={e=>void saveMember(e)}>
        <label>Member name<input value={member.name} maxLength={200} disabled={saving} onChange={e=>setMember({...member,name:e.target.value})}/></label><label>Membership number<input value={member.membership_number} maxLength={40} disabled={saving} onChange={e=>setMember({...member,membership_number:e.target.value})} placeholder="MEM-001"/></label>
        <div className="hs-fields"><label>Phone<input type="tel" autoComplete="tel" value={member.phone} maxLength={30} disabled={saving} onChange={e=>setMember({...member,phone:e.target.value})}/></label><label>Email<input type="email" value={member.email} disabled={saving} onChange={e=>setMember({...member,email:e.target.value})}/></label></div><label>Notes<textarea rows={2} value={member.notes} maxLength={250} disabled={saving} onChange={e=>setMember({...member,notes:e.target.value})}/></label>
        </form></FrontOfficeDialog>}
    {manageDialog==='table'&&<FrontOfficeDialog title={editingTable?'Edit POS table':'Add POS table'} subtitle={val(outlets.find(row=>val(row.id)===outlet)?.name)} busy={saving} onClose={closeManageDialog} footer={<><button className="hs-button" type="button" disabled={saving} onClick={closeManageDialog}>Cancel</button><button form="axis-pos-table" type="submit" className="hs-button hs-button-primary" disabled={!canManage||!outlet||(Boolean(editingTable)&&!table.code.trim())||saving}>{editingTable?'Save table':'Add table'}</button></>}><Notice message={error}/><form id="axis-pos-table" className="hs-booking-form" onSubmit={e=>void saveTable(e)}>

        <label>Table code<input value={table.code} maxLength={30} disabled={!canManage||saving} onChange={e=>setTable({...table,code:e.target.value})} placeholder="Generated on save"/>{!editingTable&&<small>Leave blank for automatic generation.</small>}</label>
        <label>Display name (optional)<input value={table.name} maxLength={100} disabled={!canManage||saving} onChange={e=>setTable({...table,name:e.target.value})} placeholder="Garden table"/></label>
        <div className="hs-fields"><label>Seats<input type="number" min="1" max="255" value={table.seats} disabled={!canManage||saving} onChange={e=>setTable({...table,seats:e.target.value})}/></label><label>Display order<input type="number" min="0" value={table.sort_order} disabled={!canManage||saving} onChange={e=>setTable({...table,sort_order:e.target.value})}/></label></div>
        </form></FrontOfficeDialog>}
    <section className="hs-panel"><div className="hs-panel-body axis-pos-dialog-actions"><label>Assigned outlet<select value={outlet} disabled={saving||busy} onChange={e=>{setOutlet(e.target.value);setReservation(old=>({...old,table:''}));setEditingTable('')}}><option value="">Choose outlet</option>{outlets.map(row=><option key={val(row.id)} value={val(row.id)}>{val(row.name)}</option>)}</select></label></div></section>
    <div className="hs-columns hs-pos-management-grid">
      <section className="hs-panel"><div className="hs-panel-head"><h2>POS tables</h2><div className="axis-pos-dialog-actions"><span>{selectedTables.length} configured</span>{canManage&&<button type="button" className="hs-button hs-button-primary" disabled={!outlet||saving||busy} onClick={()=>showManageDialog('table')}>Add table</button>}</div></div><div className="axis-fb-manager-table-grid">{selectedTables.map(row=><RestaurantTableCard key={val(row.id)} table={row} selected={editingTable===val(row.id)} configuration={row.is_active===false} disabled={!canManage||row.is_active===false||tableServiceState(row)!=='available'||saving||busy} onSelect={()=>{if(!app.user.permissions.includes('hospitality.change_postable'))return;showManageDialog('table');setEditingTable(val(row.id));setOutlet(val(row.outlet));setTable({code:val(row.code),name:val(row.name),seats:val(row.seats),sort_order:val(row.sort_order)})}}/>)}</div><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Code</th><th>Name</th><th>Seats</th><th>Active</th></tr></thead><tbody>{selectedTables.map(row=><tr key={val(row.id)}><td><strong>{val(row.code)}</strong></td><td>{val(row.name)||'—'}</td><td>{val(row.seats)}</td><td><span className="hs-pill">{row.is_active===false?'inactive':'active'}</span></td></tr>)}</tbody></table></div></section>
      <section className="hs-panel"><div className="hs-panel-head"><h2>POS membership</h2><div className="axis-pos-dialog-actions"><span>Customer loyalty directory</span><button type="button" className="hs-button hs-button-primary" disabled={saving||busy} onClick={()=>showManageDialog('member')}>Register member</button></div></div><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Number</th><th>Member</th><th>Phone</th><th>Status</th></tr></thead><tbody>{memberships.map(row=><tr key={val(row.id)}><td><strong>{val(row.membership_number)}</strong></td><td>{val(row.name)}</td><td>{val(row.phone)||'—'}</td><td><span className="hs-pill">{row.is_active===false?'inactive':'active'}</span></td></tr>)}</tbody></table></div></section>
    </div>
    <section className="hs-panel"><div className="hs-panel-head"><h2>Restaurant reservations</h2><div className="axis-pos-dialog-actions"><span>Separate from room reservations</span><button type="button" className="hs-button hs-button-primary" disabled={!outlet||saving||busy} onClick={()=>showManageDialog('reservation')}>New reservation</button></div></div><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Reference</th><th>Guest</th><th>Booked for</th><th>Table</th><th>Party</th><th>Status</th></tr></thead><tbody>{reservations.filter(row=>!outlet||val(row.outlet)===outlet).map(row=><tr key={val(row.id)}><td><strong>{val(row.reference)}</strong></td><td>{val(row.guest_name)}</td><td>{val(row.booked_for).replace('T',' ')}</td><td>{val(row.table_code)||'Unallocated'}</td><td>{val(row.party_size)}</td><td><span className="hs-pill">{val(row.status).replace('_',' ')}</span></td></tr>)}</tbody></table></div></section>
  </div>
}

export function KitchenDisplayWorkspace() {
  const app=useApp()
  return <ScopedKitchenDisplay key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'kitchen-display')}/>
}
function ScopedKitchenDisplay() {
  const [tickets,setTickets]=useState<Row[]>([])
  const [password,setPassword]=useState(''),[verified,setVerified]=useState(false)
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[success,setSuccess]=useState('')
  const [lastChecked,setLastChecked]=useState<number|null>(null),[stale,setStale]=useState(false)
  const [statusFilter,setStatusFilter]=useState(''),[search,setSearch]=useState(''),[outletFilter,setOutletFilter]=useState('')
  const [now,setNow]=useState(()=>Date.now())
  const [cancellationReview,setCancellationReview]=useState<{ticket:string;cancellation:string;decision:'approved'|'rejected'}|null>(null)
  const [cancellationNote,setCancellationNote]=useState('')
  const lock=useRef(false),mounted=useRef(true)
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[])
  const fetchQueue=useCallback(async()=>{
    const current=captureSessionGuard()
    try{
      const rows=await readBackendRecords('hospitality-kitchen-tickets')
      if(!current()||!mounted.current)return false
      if(!Array.isArray(rows))throw Error('Kitchen queue response unavailable.')
      setTickets(rows);setLastChecked(Date.now());setNow(Date.now());setStale(false);setError('')
      return true
    }catch(e){if(current()&&mounted.current){setStale(true);setError(errorMessage(e))}return false}
  },[])
  const load=useCallback(async()=>{
    if(lock.current)return
    lock.current=true
    setBusy(true)
    try{await fetchQueue()}finally{lock.current=false;if(mounted.current)setBusy(false)}
  },[fetchQueue])
  useEffect(()=>{
    if(!verified)return
    void load()
    const refresh=()=>{if(document.visibilityState==='visible')void load()}
    const timer=window.setInterval(refresh,15000)
    const ageTimer=window.setInterval(()=>setNow(Date.now()),15000)
    document.addEventListener('visibilitychange',refresh)
    return()=>{window.clearInterval(timer);window.clearInterval(ageTimer);document.removeEventListener('visibilitychange',refresh)}
  },[verified,load])
  const unlock=async(event:FormEvent<HTMLFormElement>)=>{
    event.preventDefault()
    if(lock.current||!password)return
    lock.current=true;setBusy(true);setError('')
    const current=captureSessionGuard()
    try{
      await createBackendRecord('hospitality-kitchen-tickets/verify-access',{password})
      if(current()&&mounted.current){setPassword('');setVerified(true);setSuccess('Kitchen Display System unlocked. Review your assigned outlet tickets.')}
    }catch(e){if(current()&&mounted.current)setError(errorMessage(e))}
    finally{lock.current=false;if(mounted.current)setBusy(false)}
  }
  const progress=async(id:string,action:'seen'|'start'|'ready')=>{
    if(lock.current||stale||!lastChecked)return
    lock.current=true;setBusy(true);setError('');setSuccess('')
    const current=captureSessionGuard()
    try{
      await runBackendAction('hospitality-kitchen-tickets',id,action)
      if(current()&&mounted.current){setSuccess('KOT progress updated.');await fetchQueue()}
    }catch(e){if(current()&&mounted.current){setError(errorMessage(e));setStale(true)}}
    finally{lock.current=false;if(mounted.current)setBusy(false)}
  }
  const reviewCancellation=async()=>{
    if(!cancellationReview||cancellationNote.trim().length<8||lock.current||stale||!lastChecked)return
    const {ticket,cancellation,decision}=cancellationReview
    lock.current=true;setBusy(true);setError('');setSuccess('')
    const current=captureSessionGuard()
    try{
      await runBackendAction('hospitality-kitchen-tickets',ticket,'review-cancellation',{cancellation,decision,note:cancellationNote.trim()})
      if(current()&&mounted.current){setCancellationReview(null);setCancellationNote('');setSuccess('Cancellation decision recorded.');await fetchQueue()}
    }catch(e){if(current()&&mounted.current){setError(errorMessage(e));setStale(true)}}
    finally{lock.current=false;if(mounted.current)setBusy(false)}
  }
  const groups: Array<[string,string]>=[['new','New'],['seen','Seen'],['processing','Processing'],['ready','Ready'],['cancelled','Cancelled']]
  const outlets=Array.from(new Set(tickets.map(ticket=>val(ticket.outlet_name)).filter(Boolean))).sort()
  const query=search.trim().toLowerCase()
  const filtered=tickets.filter(ticket=>(!outletFilter||val(ticket.outlet_name)===outletFilter)&&(!query||[ticket.ticket_number,ticket.table_reference,ticket.check_reference,...(Array.isArray(ticket.lines)?(ticket.lines as Row[]).map(line=>line.item_name_snapshot):[])].some(value=>val(value).toLowerCase().includes(query))))
  const displayedGroups=groups.filter(([status])=>!statusFilter||status===statusFilter)
  return <div className="hs-workspace hs-kitchen-workspace axis-kitchen-live">
    <PageHeader eyebrow="Food & beverage · Chef station" title="Kitchen Display System" subtitle="Chef-controlled KOT queue. New, Seen, Processing and Ready are visible back in the POS order." refresh={()=>{if(verified)void load()}} busy={busy||!verified}/>
    <Notice message={error}/><Notice message={success} kind="success"/>
    {!verified?<section className="hs-panel hs-kitchen-unlock"><div className="hs-panel-head"><h2>Enter chef password</h2><span>Uses the signed-in chef account; no password is stored by the POS.</span></div><form className="hs-panel-body hs-booking-form" onSubmit={e=>void unlock(e)}><label>Account password<input type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)}/></label><button className="hs-button hs-button-primary" disabled={busy||!password}>Access kitchen queue</button></form></section>:<>
      <section className="hs-panel axis-kitchen-control">
        <div className="hs-panel-head"><div><h2>Kitchen service board</h2><p className="axis-fb-hint">{stale?'Last refresh failed. Review the queue before changing ticket status.':lastChecked?'Auto-refresh every 15 seconds while visible.':'Loading assigned kitchen tickets…'}</p></div><span className="axis-kitchen-fresh" data-stale={stale||!lastChecked}>{lastChecked?'Checked '+new Date(lastChecked).toLocaleTimeString('en-UG',{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:'Africa/Kampala'}):'Waiting for kitchen status'}</span></div>
        <div className="axis-kitchen-status-tabs" aria-label="Kitchen stage filters">{[['','All stages'],...groups].map(([status,label])=><button type="button" className={'hs-button'+(statusFilter===status?' hs-button-primary':'')} aria-pressed={statusFilter===status} key={status} onClick={()=>setStatusFilter(status)}><span>{label}</span><b>{lastChecked?filtered.filter(ticket=>!status||val(ticket.status)===status).length:'—'}</b></button>)}</div>
        <div className="axis-pos-filterbar"><label>Find kitchen ticket<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Ticket, table, check or menu item"/></label><label>Assigned outlet<select value={outletFilter} onChange={e=>setOutletFilter(e.target.value)}><option value="">All assigned outlets</option>{outlets.map(name=><option key={name}>{name}</option>)}</select></label><button type="button" className="hs-button" onClick={()=>{setSearch('');setOutletFilter('');setStatusFilter('')}}>Clear filters</button></div>
      </section>
      <div className="hs-kitchen-columns" aria-busy={busy}>{displayedGroups.map(([status,label])=>{
        const matches=filtered.filter(ticket=>val(ticket.status)===status).sort((a,b)=>['ready','cancelled'].includes(status)?val(b.created_at).localeCompare(val(a.created_at)):val(a.created_at).localeCompare(val(b.created_at)))
        return <section className="hs-kitchen-column" data-stage={status} data-empty-all={!statusFilter&&filtered.length>0&&!matches.length} key={status}><header><h2>{label}</h2><span>{lastChecked?matches.length:'—'}</span></header><div>{matches.map(ticket=>{
          const lines=Array.isArray(ticket.lines)?ticket.lines as Row[]:[]
          const action=status==='new'?'seen':status==='seen'?'start':status==='processing'?'ready':''
          return <article className={`hs-kot-card hs-kot-${status}`} key={val(ticket.id)}>
            <div className="hs-kot-card-head"><strong>{val(ticket.ticket_number)}</strong><span>{val(ticket.table_reference)||'Walk-in'}</span></div>
            <p>{val(ticket.outlet_name)||'Assigned outlet'} · Check {val(ticket.check_reference)}</p>
            {!['ready','cancelled'].includes(status)&&<span className="axis-kot-age">{ticketAgeLabel(ticket.created_at,now)}</span>}
            <ul>{lines.map(line=>{const cancellation=line.cancellation as Row|null|undefined;return <li key={val(line.id)}><strong>{val(line.quantity).replace(/(?:\.0+|(\.\d*?[1-9])0+)$/,'$1')} ×</strong> {val(line.item_name_snapshot)}{line.order_note&&<small className="axis-kot-note">{val(line.order_note)}</small>}{line.voided_at?<small>Cancelled — do not prepare</small>:cancellation?.status==='pending'&&<div className="axis-kot-cancel"><small>Cancellation requested: {val(cancellation.reason)}</small><button type="button" className="hs-button" disabled={busy||stale||!lastChecked} onClick={()=>{setCancellationNote('');setCancellationReview({ticket:val(ticket.id),cancellation:val(cancellation.id),decision:'approved'})}}>Confirm not prepared</button><button type="button" className="hs-button" disabled={busy||stale||!lastChecked} onClick={()=>{setCancellationNote('');setCancellationReview({ticket:val(ticket.id),cancellation:val(cancellation.id),decision:'rejected'})}}>Reject</button></div>}</li>})}</ul>
            <footer><small>Sent {val(ticket.created_at).replace('T',' ').slice(0,16)}</small>{action&&<button className="hs-button hs-button-primary" disabled={busy||stale||!lastChecked||(action==='start'&&lines.some(line=>(line.cancellation as Row|null|undefined)?.status==='pending'))} onClick={()=>void progress(val(ticket.id),action as 'seen'|'start'|'ready')}>{action==='seen'?'Mark seen':action==='start'?'Start preparation':'Mark ready'}</button>}</footer>
          </article>
        })}{!matches.length&&<p className="hs-kitchen-empty">{lastChecked?'No '+label.toLowerCase()+' KOTs match this view.':'Queue not loaded.'}</p>}</div></section>
      })}</div>
      {cancellationReview&&<FrontOfficeDialog title={cancellationReview.decision==='approved'?'Confirm kitchen cancellation':'Reject kitchen cancellation'} subtitle="Chef decision · preparation evidence" busy={busy} onClose={()=>{setCancellationReview(null);setCancellationNote('')}} footer={<><button type="button" className="hs-button" disabled={busy} onClick={()=>{setCancellationReview(null);setCancellationNote('')}}>Cancel</button><button type="button" className="hs-button hs-button-primary" disabled={busy||stale||cancellationNote.trim().length<8} onClick={()=>void reviewCancellation()}>Record decision</button></>}>
        <Notice message={error}/><p>{cancellationReview.decision==='approved'?'Confirm preparation has NOT begun. This records a chef decision on the original item.':'Document why this cancellation cannot be approved.'}</p><label>Decision reason<textarea value={cancellationNote} onChange={e=>setCancellationNote(e.target.value)} rows={3} maxLength={250} disabled={busy}/></label>
      </FrontOfficeDialog>}
    </>}
  </div>
}
