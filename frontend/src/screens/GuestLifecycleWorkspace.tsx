import { useEffect, useRef, useState, type FormEvent } from 'react'
import { OperationalHeader } from '../components/OperationalWorkspace'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import { createBackendRecord, errorMessage, readBackendPayload } from '../lib/api'
import { confirmAction } from '../lib/systemDialogs'

type Guest = { id:string; name:string; phone:string; email:string; nationality:string; vip:boolean }
type GuestDetail = Guest & { preferences:string; registered_at:string; version:string }
type Stay = { id:string; reference:string; arrival_date:string; departure_date:string; status:string; room_number:string|null; adults:number; children:number; checked_in_at:string|null; booking_notes:string; registration_revision:number|null }
type Directory = { results:Guest[]; count:number; page:number; pages:number }
type Profile = { guest:GuestDetail; counts:{total:number;completed:number;active:number;upcoming:number}; stays:Stay[]; page:number; pages:number; can_edit:boolean; can_manage_vip:boolean }
type Card = { id:string; revision:number; identity_type:string; identity_label:string; snapshot:{property:string;guest_name:string;nationality:string;reference:string;room_number:string;arrival_date:string;departure_date:string;adults:number;children:number}; special_requests:string; verified_at:string; verified_by:string; guest_acknowledged:boolean; correction_reason:string; matches_current_booking:boolean }
type Registration = { reservation:Stay; guest:{id:string;name:string;nationality:string}; latest:Card|null; can_capture:boolean; can_correct:boolean }
type RegistrationDraft = { request_id:string; expected_revision:number; identity_type:string; identity_verified:boolean; guest_acknowledged:boolean; special_requests:string; correction_reason:string }
const dateTime = (value:string|null|undefined) => {
  if(!value)return 'Not recorded'
  const d=new Date(value)
  return Number.isNaN(d.valueOf())?'Not recorded':new Intl.DateTimeFormat('en-UG',{dateStyle:'medium',timeStyle:'short',timeZone:'Africa/Kampala'}).format(d)
}
const display=(value:string|null|undefined)=>value?.trim()||'Not supplied'
const stateLabel=(value:string)=>value.replaceAll('_',' ')
const profilePath=(id:string)=>'hospitality-guest-lifecycle/'+encodeURIComponent(id)
const registrationPath=(id:string)=>'hospitality-stay-registration/'+encodeURIComponent(id)

function Pager({page,pages,onChange,disabled}:{page:number;pages:number;onChange:(page:number)=>void;disabled:boolean}){
  return <div className="axis-audit-pager"><span>Page {page} of {pages}</span><div className="hs-inline-actions"><button type="button" className="hs-button" disabled={disabled||page<=1} onClick={()=>onChange(page-1)}>Previous</button><button type="button" className="hs-button" disabled={disabled||page>=pages} onClick={()=>onChange(page+1)}>Next</button></div></div>
}

export default function GuestLifecycleWorkspace({initialGuestId='',initialReservationId='',onBack,onReviewReservation}:{initialGuestId?:string;initialReservationId?:string;onBack?:()=>void;onReviewReservation?:(id:string)=>void}){
 const [selection,setSelection]=useState(initialGuestId)
 const [cardId,setCardId]=useState(initialReservationId)
 const [query,setQuery]=useState(''),[submitted,setSubmitted]=useState(''),[vipOnly,setVipOnly]=useState(false)
 const [page,setPage]=useState(1),[historyPage,setHistoryPage]=useState(1),[revision,setRevision]=useState(0)
 const [directory,setDirectory]=useState<Directory|null>(null),[profile,setProfile]=useState<Profile|null>(null)
 const [loading,setLoading]=useState(true),[error,setError]=useState('')
 const [editing,setEditing]=useState(false),[preferences,setPreferences]=useState(''),[vip,setVip]=useState(false),[reason,setReason]=useState(''),[saving,setSaving]=useState(false),[saveError,setSaveError]=useState('')
 const saveLock=useRef(false)
 useEffect(()=>{
  let active=true
  setLoading(true);setError('');setProfile(null);setDirectory(null);setEditing(false);setSaveError('')
  const request=selection
    ?readBackendPayload<Profile>(profilePath(selection)+'?page='+historyPage).then(value=>{if(active)setProfile(value)})
    :readBackendPayload<Directory>('hospitality-guest-lifecycle?q='+encodeURIComponent(submitted)+'&page='+page+'&vip_only='+vipOnly).then(value=>{if(active)setDirectory(value)})
  void request.catch(e=>{if(active)setError(errorMessage(e))}).finally(()=>{if(active)setLoading(false)})
  return()=>{active=false}
 },[selection,historyPage,submitted,page,vipOnly,revision])
 const refresh=()=>setRevision(n=>n+1)
 const showGuest=(id:string)=>{setSelection(id);setHistoryPage(1);setProfile(null)}
 const closeProfile=()=>{setSelection('');setProfile(null);setEditing(false);setHistoryPage(1)}
 const beginEdit=()=>{if(profile){setPreferences(profile.guest.preferences);setVip(profile.guest.vip);setReason('');setSaveError('');setEditing(true)}}
 const save=async(event:FormEvent<HTMLFormElement>)=>{
  event.preventDefault()
  if(!profile?.can_edit||saving||saveLock.current||reason.trim().length<8)return
  saveLock.current=true;setSaving(true);setSaveError('')
  try{
   await createBackendRecord(profilePath(profile.guest.id),{expected_version:profile.guest.version,preferences:preferences.trim(),reason:reason.trim(),...(profile.can_manage_vip?{vip}:{})})
   setEditing(false);refresh()
  }catch(e){setSaveError(errorMessage(e))}
  finally{saveLock.current=false;setSaving(false)}
 }
 const closeEdit=async()=>{if(saving)return;if((preferences!==profile?.guest.preferences||vip!==profile?.guest.vip||reason.trim())&&!(await confirmAction('Discard the unsaved guest profile changes?')))return;setEditing(false);setSaveError('')}
 return <div className="hs-workspace axis-guest-lifecycle">
  <OperationalHeader area="Front Office" title={selection?'Guest profile':'Guest Profiles'} icon="person" description={selection?'Property registration, stay history and verified registration cards.':'Search all guests registered at your property.'}
   actions={<div className="hs-inline-actions">{onBack&&<button type="button" className="hs-button" disabled={saving} onClick={onBack}>Reservations Desk</button>}{selection&&<button type="button" className="hs-button" disabled={saving} onClick={closeProfile}>Guest directory</button>}<button type="button" className="hs-button" disabled={loading||saving} onClick={refresh}>{loading?'Refreshing…':'Refresh'}</button></div>}/>
  {error&&<section className="hs-panel"><div className="hs-panel-body"><div className="hs-notice hs-notice-error" role="alert">{error}</div><button className="hs-button" type="button" onClick={refresh}>Retry records</button></div></section>}
  {loading&&<div className="hs-notice hs-notice-info" role="status">Loading verified property records…</div>}
  {!selection&&<section className="hs-panel">
   <div className="hs-panel-head"><h2>Guest directory</h2><span>{directory?directory.count+' guests':loading?'Loading…':'Unavailable'}</span></div>
   <form className="hs-panel-body axis-guest-search" onSubmit={e=>{e.preventDefault();setPage(1);setSubmitted(query.trim());refresh()}}>
    <label>Find guest<input value={query} maxLength={200} onChange={e=>setQuery(e.target.value)} type="search" placeholder="Name, phone or email"/></label>
    <label className="axis-guest-check"><input type="checkbox" checked={vipOnly} onChange={e=>{setVipOnly(e.target.checked);setPage(1)}}/> VIP guests only</label>
    <button type="submit" className="hs-button hs-button-primary" disabled={loading}>Search</button><button type="button" className="hs-button" onClick={()=>{setQuery('');setSubmitted('');setVipOnly(false);setPage(1);refresh()}}>Clear</button>
   </form>
   {directory&&<><div className="hs-table-wrap" role="region" aria-label="Guest directory table" tabIndex={0}><table className="hs-table"><thead><tr><th>Guest</th><th>Contact</th><th>Nationality</th><th>Profile</th></tr></thead><tbody>
    {directory.results.map(guest=><tr key={guest.id}><td><strong>{guest.name}</strong>{guest.vip&&<span className="axis-guest-vip">VIP</span>}</td><td><span>{display(guest.phone)}</span>{guest.email&&<small className="axis-reservation-guest">{guest.email}</small>}</td><td>{display(guest.nationality)}</td><td><button className="hs-button" type="button" onClick={()=>showGuest(guest.id)} aria-label={'View profile for '+guest.name}>View profile</button></td></tr>)}
   </tbody></table>{!directory.results.length&&<div className="hs-empty">No guests match your search.</div>}</div><Pager page={directory.page} pages={directory.pages} disabled={loading} onChange={setPage}/></>}
  </section>}
  {profile&&selection&&<>
   <section className="hs-panel axis-guest-profile">
    <div className="hs-panel-body">
     <div className="axis-guest-profile-top"><div className="axis-guest-avatar" aria-hidden="true">{profile.guest.name.trim().split(/\s+/).slice(0,2).map(w=>w[0]).join('').toUpperCase()}</div><div><h2>{profile.guest.name} {profile.guest.vip&&<span className="axis-guest-vip">VIP</span>}</h2><p>Registered {dateTime(profile.guest.registered_at)}</p></div>{profile.can_edit&&<button className="hs-button" type="button" disabled={loading} onClick={beginEdit}>Edit guest preferences</button>}</div>
     <dl className="axis-guest-details"><div><dt>Telephone</dt><dd>{display(profile.guest.phone)}</dd></div><div><dt>Email</dt><dd>{display(profile.guest.email)}</dd></div><div><dt>Nationality</dt><dd>{display(profile.guest.nationality)}</dd></div><div><dt>Guest preferences</dt><dd>{display(profile.guest.preferences)}</dd></div></dl>
    </div>
   </section>
   <div className="hs-stats axis-guest-metrics">{([{label:'Reservations',value:profile.counts.total},{label:'Completed stays',value:profile.counts.completed},{label:'In house',value:profile.counts.active},{label:'Upcoming',value:profile.counts.upcoming}]).map(item=><div key={item.label} className="hs-metric"><span>{item.label}</span><strong>{item.value}</strong></div>)}</div>
   <section className="hs-panel"><div className="hs-panel-head"><h2>Stay history</h2><span>Property records</span></div>
    <div className="hs-table-wrap" tabIndex={0} role="region" aria-label="Guest stay history"><table className="hs-table"><thead><tr><th>Reservation</th><th>Arrival – departure</th><th>Room</th><th>Status</th><th>Registration</th><th>Action</th></tr></thead><tbody>
     {profile.stays.map(stay=><tr key={stay.id}><td><strong>{stay.reference}</strong>{stay.booking_notes&&<small className="axis-reservation-guest">Booking note recorded</small>}</td><td>{stay.arrival_date}<small className="axis-reservation-guest">to {stay.departure_date}</small></td><td>{stay.room_number||'Unassigned'}</td><td><span className="hs-pill">{stateLabel(stay.status)}</span></td><td>{stay.registration_revision?'Recorded · v'+stay.registration_revision:'Not recorded'}</td><td><div className="hs-inline-actions"><button className="hs-button" type="button" onClick={()=>setCardId(stay.id)}>{stay.registration_revision?'View card':'Registration card'}</button>{onReviewReservation&&<button className="hs-button" type="button" onClick={()=>onReviewReservation(stay.id)}>Review stay</button>}</div></td></tr>)}
    </tbody></table>{!profile.stays.length&&<div className="hs-empty">No reservations recorded for this guest at this property.</div>}</div>
    <Pager page={profile.page} pages={profile.pages} disabled={loading} onChange={setHistoryPage}/>
   </section>
  </>}
  {editing&&profile&&<FrontOfficeDialog title="Guest preferences" subtitle={profile.guest.name} onClose={()=>void closeEdit()} busy={saving}>
    <form className="hs-panel-body hs-booking-form" onSubmit={e=>void save(e)}>
     <label>Preferences and recurring requests<textarea value={preferences} maxLength={500} rows={4} disabled={saving} onChange={e=>setPreferences(e.target.value)} placeholder="E.g. non-smoking room, extra pillows"/></label>
     <small>Record only relevant service preferences; do not enter identity numbers, payment credentials or sensitive personal information.</small>
     {profile.can_manage_vip&&<label className="axis-guest-check"><input type="checkbox" checked={vip} disabled={saving} onChange={e=>setVip(e.target.checked)}/> VIP guest</label>}
     <label>Reason for update<textarea value={reason} minLength={8} maxLength={250} rows={2} required disabled={saving} onChange={e=>setReason(e.target.value)}/></label>
     {saveError&&<div className="hs-notice hs-notice-error" role="alert">{saveError}</div>}
     <div className="hs-inline-actions"><button type="submit" className="hs-button hs-button-primary" disabled={saving||reason.trim().length<8}>{saving?'Saving…':'Save preferences'}</button><button type="button" className="hs-button" disabled={saving} onClick={()=>void closeEdit()}>Cancel</button></div>
    </form>
  </FrontOfficeDialog>}
  {cardId&&<RegistrationDialog key={cardId} reservationId={cardId} onClose={()=>{setCardId('');refresh()}}/>}
 </div>
}

function printRegistration(card:Card){
 const popup=window.open('','_blank','width=780,height=880')
 if(!popup)throw new Error('Printing window could not open. Allow pop-ups for this site and try again.')
 popup.opener=null
 const doc=popup.document
 doc.title='Guest registration '+card.snapshot.reference+' v'+card.revision
 const style=doc.createElement('style')
 style.textContent='@page{size:A4;margin:18mm}body{font-family:Arial,sans-serif;color:#202824;margin:24px;font-size:13px}h1{font-size:24px;margin-bottom:6px}h2{font-size:16px;margin-top:24px}p{line-height:1.5}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #bbb;padding:10px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{width:34%;font-weight:600;background:#f4f5f3}.signatures{display:grid;grid-template-columns:1fr 1fr;gap:28px;margin-top:55px}.signatures p{border-top:1px solid #333;padding-top:8px}@media print{body{margin:0}}'
 doc.head.append(style)
 const element=(tag:string,value:string)=>{const node=doc.createElement(tag);node.textContent=value;return node}
 const body=doc.body
 body.append(element('h1',card.snapshot.property),element('h2','Guest registration card'),element('p',card.snapshot.reference+' · Revision '+card.revision))
 const table=doc.createElement('table')
 const rows=[
  ['Lead guest',card.snapshot.guest_name],['Nationality',display(card.snapshot.nationality)],['Room',display(card.snapshot.room_number)],
  ['Arrival',card.snapshot.arrival_date],['Departure',card.snapshot.departure_date],['Guests',card.snapshot.adults+' adults · '+card.snapshot.children+' children'],
  ['Identification verified',card.identity_label],['Verified by',card.verified_by],['Date and time (EAT)',dateTime(card.verified_at)],
  ['Special requests',display(card.special_requests)],['Guest acknowledgment','Recorded by authorized staff'],
 ]
 for(const [label,value] of rows){const row=table.insertRow();row.append(element('th',label),element('td',value))}
 body.append(table,element('p','Staff-attested verification. No identification number or document image is stored. This record is not an electronic signature.'))
 if(!card.matches_current_booking)body.append(element('p','Recorded details differ from the current booking or guest profile. Review the latest booking before use.'))
 const signatures=doc.createElement('div');signatures.className='signatures';signatures.append(element('p','Guest signature / date'),element('p','Front office staff signature / date'));body.append(signatures,element('p','Powered by Tafiti Automate'))
 popup.focus();popup.print()
}

function RegistrationDialog({reservationId,onClose}:{reservationId:string;onClose:()=>void}){
 const [record,setRecord]=useState<Registration|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState(''),[revision,setRevision]=useState(0)
 const [editing,setEditing]=useState(false),[method,setMethod]=useState(''),[verified,setVerified]=useState(false),[acknowledged,setAcknowledged]=useState(false),[requests,setRequests]=useState(''),[reason,setReason]=useState(''),[saving,setSaving]=useState(false)
 const request=useRef<RegistrationDraft|null>(null),locked=useRef(false)
 useEffect(()=>{
  let active=true
  setLoading(true);setError('');setRecord(null);setEditing(false);request.current=null
  void readBackendPayload<Registration>(registrationPath(reservationId)).then(value=>{if(active)setRecord(value)})
    .catch(e=>{if(active)setError(errorMessage(e))}).finally(()=>{if(active)setLoading(false)})
  return()=>{active=false}
 },[reservationId,revision])
 const begin=()=>{if(!record)return;setMethod(record.latest?.identity_type||'');setVerified(false);setAcknowledged(false);setRequests(record.latest?.special_requests||'');setReason('');setError('');request.current=null;setEditing(true)}
 const save=async(e:FormEvent<HTMLFormElement>)=>{
  e.preventDefault()
  if(!record||(!record.can_capture&&!record.can_correct)||!method||!verified||!acknowledged||locked.current)return
  if(record.latest&&reason.trim().length<8)return
  if(!request.current)request.current={request_id:crypto.randomUUID(),expected_revision:record.latest?.revision||0,identity_type:method,identity_verified:verified,guest_acknowledged:acknowledged,special_requests:requests.trim(),correction_reason:reason.trim()}
  locked.current=true;setSaving(true);setError('')
  try{
   const result=await createBackendRecord(registrationPath(reservationId),request.current)
   setRecord(result as Registration);setEditing(false);request.current=null
  }catch(e){setError(errorMessage(e)+' Refresh to verify whether a registration was recorded, or retry the same request.')}
  finally{locked.current=false;setSaving(false)}
 }
 const close=async()=>{if(saving)return;if(editing&&!(await confirmAction('Leave this registration form? Any confirmed server record will remain stored.')))return;onClose()}
 const refresh=async()=>{if(editing&&!(await confirmAction('Refresh registration and discard the unsaved form?')))return;setRevision(n=>n+1)}
 const card=record?.latest
 const frozen=Boolean(request.current)
 return <FrontOfficeDialog title="Guest registration card" subtitle={record?.reservation.reference} wide busy={saving} onClose={()=>void close()}>
  <div className="hs-panel-body">
   {loading&&<div role="status" className="hs-notice hs-notice-info">Loading registration record…</div>}
   {error&&<div role="alert" className="hs-notice hs-notice-error">{error}</div>}
   {record&&<>
    <dl className="axis-guest-details"><div><dt>Guest</dt><dd>{record.guest.name}</dd></div><div><dt>Nationality</dt><dd>{display(record.guest.nationality)}</dd></div><div><dt>Room</dt><dd>{record.reservation.room_number||'Unassigned'}</dd></div><div><dt>Scheduled stay</dt><dd>{record.reservation.arrival_date} – {record.reservation.departure_date}</dd></div><div><dt>Booking notes</dt><dd>{display(record.reservation.booking_notes)}</dd></div></dl>
    {card?<section className="axis-guest-card-preview"><div className="axis-guest-profile-top"><div><h3>Verified registration · v{card.revision}</h3><p>{card.snapshot.property} · {card.snapshot.reference}</p></div><span className="hs-pill">Recorded</span></div>
      {!card.matches_current_booking&&<div className="hs-notice hs-notice-info" role="status">The recorded card differs from current booking or guest details. The saved card is retained as evidence; an authorized manager can record a correction during the stay.</div>}
      <dl className="axis-guest-details"><div><dt>Lead guest</dt><dd>{card.snapshot.guest_name}</dd></div><div><dt>Recorded room</dt><dd>{display(card.snapshot.room_number)}</dd></div><div><dt>Recorded dates</dt><dd>{card.snapshot.arrival_date} – {card.snapshot.departure_date}</dd></div><div><dt>Identification type</dt><dd>{card.identity_label}</dd></div><div><dt>Verified by</dt><dd>{card.verified_by}</dd></div><div><dt>Verified at (EAT)</dt><dd>{dateTime(card.verified_at)}</dd></div><div><dt>Guest acknowledgment</dt><dd>Recorded by staff</dd></div><div><dt>Special requests</dt><dd>{display(card.special_requests)}</dd></div>{card.correction_reason&&<div><dt>Correction reason</dt><dd>{card.correction_reason}</dd></div>}</dl>
      {!editing&&<div className="hs-inline-actions"><button className="hs-button hs-button-primary" type="button" onClick={()=>{try{printRegistration(card)}catch(e){setError(errorMessage(e))}}}>Print registration card</button>{record.can_correct&&<button className="hs-button" type="button" onClick={begin}>Record correction</button>}</div>}
     </section>:<div className="hs-notice hs-notice-info">No verified registration card has been recorded for this stay. {record.can_capture?'Verify the original identification and confirm the guest details before recording.':'Only authorized reception or management staff may record verification on an assigned, active stay within its dates.'}</div>}
    {!editing&&record.can_capture&&<button className="hs-button hs-button-primary" type="button" onClick={begin}>Record guest verification</button>}
    {editing&&<form className="hs-booking-form axis-guest-card-form" onSubmit={e=>void save(e)}>
      <h3>{card?'New corrected version':'Verify guest registration'}</h3>
      <label>Identification type<select required value={method} disabled={saving||frozen} onChange={e=>setMethod(e.target.value)}><option value="">Select presented identification</option><option value="passport">Passport</option><option value="national_id">National identity card</option><option value="other_photo_id">Other acceptable photo ID</option></select></label>
      <label className="axis-guest-check"><input type="checkbox" checked={verified} disabled={saving||frozen} onChange={e=>setVerified(e.target.checked)} required/> I inspected the original identification and verified this guest.</label>
      <label className="axis-guest-check"><input type="checkbox" checked={acknowledged} disabled={saving||frozen} onChange={e=>setAcknowledged(e.target.checked)} required/> The guest confirmed the registration and stay details.</label>
      <label>Special requests for this stay<textarea value={requests} rows={3} maxLength={500} disabled={saving||frozen} onChange={e=>setRequests(e.target.value)} placeholder="Guest-confirmed service requests"/></label>
      <small>Do not record ID numbers, scans, financial credentials or other sensitive details. Acknowledgment is a staff attestation, not an electronic signature.</small>
      {card&&<label>Correction reason<textarea value={reason} rows={2} required minLength={8} maxLength={250} disabled={saving||frozen} onChange={e=>setReason(e.target.value)}/></label>}
      <button className="hs-button hs-button-primary" disabled={saving||!method||!verified||!acknowledged||Boolean(card&&reason.trim().length<8)} type="submit">{saving?'Recording…':frozen?'Retry same request':card?'Save corrected registration':'Record verified registration'}</button>
    </form>}
   </>}
   <div className="hs-inline-actions"><button className="hs-button" type="button" disabled={loading||saving} onClick={()=>void refresh()}>Refresh registration</button><button className="hs-button" type="button" disabled={saving} onClick={()=>void close()}>Close</button></div>
  </div>
 </FrontOfficeDialog>
}
