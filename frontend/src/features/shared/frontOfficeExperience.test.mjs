import assert from 'node:assert/strict'
import {test} from 'node:test'
import {roomState,availabilityKey,reservationMatches} from './frontOfficeExperience.ts'
test('room board separates occupancy, housekeeping, inactive and unknown states',()=>{
 const room={is_active:true,status:'vacant',housekeeping_status:'clean'}
 assert.equal(roomState(room),'ready')
 assert.equal(roomState({...room,housekeeping_status:'dirty'}),'vacant')
 assert.equal(roomState({...room,status:'occupied'}),'occupied')
 assert.equal(roomState({...room,status:'out_of_order'}),'out_of_order')
 assert.equal(roomState({...room,is_active:false}),'inactive')
 assert.equal(roomState({status:'vacant'}),'unknown')
})
test('availability keys require an ordered date pair and change when dates change',()=>{
 assert.equal(availabilityKey('2026-12-14','2026-12-15'),'2026-12-14|2026-12-15')
 assert.notEqual(availabilityKey('2026-12-14','2026-12-16'),availabilityKey('2026-12-14','2026-12-15'))
 assert.equal(availabilityKey('2026-12-15','2026-12-14'),'')
})
test('active reservation search cannot include cancelled or checked-out rows',()=>{
 const row={reference:'RES-01',status:'reserved'}
 assert.ok(reservationMatches(row,'active','101','101','Guest'))
 assert.ok(reservationMatches(row,'active','guest','101','Guest'))
 assert.equal(reservationMatches({...row,status:'cancelled'},'active','','101','Guest'),false)
 assert.ok(reservationMatches({...row,status:'cancelled'},'all','res-01','101','Guest'))
})

import {reservationsForView,roomCounts,roomTypeLabel,guestLabel,stayNights,folioBalance} from './frontOfficeExperience.ts'
test('live reservation tabs separate pending arrivals, late arrivals, due departures and history',()=>{
 const date='2026-12-29',rows=[
 {id:'arrival',status:'reserved',arrival_date:date,departure_date:'2026-12-30'},
 {id:'late',status:'reserved',arrival_date:'2026-12-28',departure_date:'2026-12-30'},
 {id:'stay',status:'checked_in',arrival_date:'2026-12-27',departure_date:'2026-12-30'},
 {id:'due',status:'checked_in',arrival_date:'2026-12-27',departure_date:date},
 {id:'overdue',status:'checked_in',arrival_date:'2026-12-26',departure_date:'2026-12-28'},
 {id:'tomorrow',status:'reserved',arrival_date:'2026-12-30',departure_date:'2026-12-31'},
 {id:'history',status:'checked_out',arrival_date:'2026-12-26',departure_date:'2026-12-27'}]
 const ids=view=>reservationsForView(rows,view,date).map(r=>r.id)
 assert.deepEqual(ids('arrivals'),['arrival','late'])
 assert.deepEqual(ids('inhouse'),['stay','due','overdue'])
 assert.deepEqual(ids('departures'),['due','overdue'])
 assert.deepEqual(ids('upcoming'),['tomorrow'])
 assert.equal(ids('history').length,7)
})
test('room availability metric excludes inactive and maintenance rooms; room labels do not invent facts',()=>{
 const ready={is_active:true,status:'vacant',housekeeping_status:'inspected'}
 assert.deepEqual(roomCounts([ready,{...ready,housekeeping_status:'dirty'},{...ready,status:'occupied'},{...ready,status:'out_of_order'},{...ready,is_active:false}]),{ready:1,dirty:1,occupied:1,sellable:3})
 assert.equal(roomTypeLabel({room_type:'2'},[{id:'2',name:'Deluxe'}]),'Deluxe')
 assert.equal(guestLabel(undefined),'Guest record unavailable')
 assert.equal(stayNights({arrival_date:'2026-12-29',departure_date:'2026-12-31'}),2)
 assert.equal(stayNights({arrival_date:'bad',departure_date:'2026-12-31'}),null)
})
test('only authoritative folio balances display a number, and blocked zero is not clearance',()=>{
 const folio={id:'f',balance:null}
 assert.deepEqual(folioBalance(folio,[]),{label:'Not verified',tone:'unknown'})
 assert.equal(folioBalance(folio,[{id:'other',posted_balance:'0'}]).tone,'unknown')
 assert.equal(folioBalance(folio,[{id:'f',posted_balance:'100.00'}]).tone,'due')
 assert.equal(folioBalance(folio,[{id:'f',posted_balance:'0.00',checkout_blockers:['Missing night']}]).tone,'review')
 assert.equal(folioBalance(folio,[{id:'f',posted_balance:'0.00',checkout_blockers:[]}]).tone,'clear')
})

import {reservationGuestRows,reservationGuestRegistered} from './frontOfficeExperience.ts'
test('reservations identify registered guests beyond the directory shortlist',()=>{
 const booking={customer:'later',guest_registered:true,guest_name:'New Guest'}
 const rows=reservationGuestRows([booking],[{id:'early',name:'Early Guest'}])
 const guests=new Map(rows.map(row=>[row.id,row]))
 assert.equal(guestLabel(guests.get('later')),'New Guest')
 assert.equal(reservationGuestRegistered(booking,new Map()),true)
 assert.equal(reservationGuestRegistered({...booking,guest_registered:false},guests),false)
 assert.equal(reservationGuestRegistered({customer:'missing'},guests),false)
})

test('missed arrivals are visible without treating valid delayed arrivals as no-shows',()=>{
 const date='2026-12-29',rows=[
 {id:'late',status:'reserved',arrival_date:'2026-12-27',departure_date:'2026-12-30'},
 {id:'missed',status:'reserved',arrival_date:'2026-12-27',departure_date:date},
 {id:'cancelled',status:'cancelled',arrival_date:'2026-12-27',departure_date:date},
 {id:'checked-in',status:'checked_in',arrival_date:'2026-12-27',departure_date:date},
 {id:'invalid',status:'reserved',arrival_date:'',departure_date:date}]
 assert.deepEqual(reservationsForView(rows,'arrivals',date).map(r=>r.id),['late'])
 assert.deepEqual(reservationsForView(rows,'missed',date).map(r=>r.id),['missed'])
})
