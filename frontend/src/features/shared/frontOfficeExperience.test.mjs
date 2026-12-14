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
