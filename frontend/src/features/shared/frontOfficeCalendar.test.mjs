import assert from 'node:assert/strict'
import { test } from 'node:test'
import { calendarDates, shiftCalendarDate, validCalendarDate, buildReservationCalendar, calendarIntersects } from './frontOfficeCalendar.ts'

const room={id:'r1',number:'101',status:'vacant',is_active:true}
const booking={id:'b1',room:'r1',status:'reserved',arrival_date:'2026-12-30',departure_date:'2027-01-02'}
const dates=calendarDates('2026-12-29',7)
const projection=(room,rows,today='2026-12-29')=>buildReservationCalendar([room],rows,dates,today)[0].segments
const states=segments=>segments.flatMap(s=>Array(s.length).fill(s.state))

test('calendar advances across month/year boundaries and leap dates without local time drift',()=>{
 assert.deepEqual(dates,['2026-12-29','2026-12-30','2026-12-31','2027-01-01','2027-01-02','2027-01-03','2027-01-04'])
 assert.equal(shiftCalendarDate('2028-02-28',1),'2028-02-29')
 assert.equal(shiftCalendarDate('2027-03-01',-1),'2027-02-28')
 assert.equal(validCalendarDate('2026-02-30'),false)
 assert.equal(validCalendarDate('2026-02-28'),true)
 assert.equal(validCalendarDate('2026-02-28T00:00:00Z'),false)
 assert.throws(()=>shiftCalendarDate('bad',1))
})
test('departure boundary is exclusive and stay bars are contiguous',()=>{
 const segments=projection(room,[booking])
 assert.deepEqual(states(segments),['clear','reserved','reserved','reserved','clear','clear','clear'])
 assert.equal(segments.find(s=>s.state==='reserved').length,3)
 assert.equal(segments.find(s=>s.state==='reserved').reservation.id,'b1')
 const adjacent={...booking,id:'b2',arrival_date:'2027-01-02',departure_date:'2027-01-04'}
 assert.deepEqual(states(projection(room,[booking,adjacent])),['clear','reserved','reserved','reserved','reserved','reserved','clear'])
 assert.equal(projection(room,[booking,adjacent]).filter(s=>s.state==='reserved').length,2)
})
test('only active reservations for the current room use scheduled nights; no invented history',()=>{
 const rows=[{...booking,status:'cancelled'},{...booking,status:'checked_out'},{...booking,room:'different-room'}]
 assert.ok(states(projection(room,rows)).every(s=>s==='clear'))
 assert.equal(calendarIntersects({...booking,status:'checked_out'},dates),false)
 assert.equal(calendarIntersects({...booking,arrival_date:'2027-01-05',departure_date:'2027-01-06'},dates),false)
 assert.equal(calendarIntersects({...booking,room:null},dates),true)
})
test('stays crossing both view boundaries are clipped to the requested grid',()=>{
 const cross={...booking,arrival_date:'2026-12-01',departure_date:'2027-02-01'}
 assert.deepEqual(projection(room,[cross]).map(s=>[s.start,s.length,s.state]),[[0,7,'reserved']])
})
test('overlapping reservations are explicitly flagged rather than hidden under a bar',()=>{
 const overlap={...booking,id:'b2',arrival_date:'2026-12-31',departure_date:'2027-01-01'}
 assert.deepEqual(states(projection(room,[booking,overlap])),['clear','reserved','conflict','reserved','clear','clear','clear'])
})
test('out of order, inactive, and unknown rooms never produce a clear booking target',()=>{
 for(const blocked of [{...room,status:'out_of_order'},{...room,is_active:false},{...room,is_active:undefined},{...room,status:''}]){
  assert.ok(states(projection(blocked,[])).every(s=>s==='blocked'))
 }
 assert.ok(states(projection({...room,status:'out_of_order'},[booking])).includes('reserved'),'Existing bookings must remain visible for review')
})
test('overdue and due-but-not-checked-out stays prevent misleading unbooked targets',()=>{
 const occupied={...room,status:'occupied'}
 const stay={...booking,status:'checked_in',arrival_date:'2026-12-20',departure_date:'2026-12-29'}
 assert.deepEqual(states(projection(occupied,[stay],'2026-12-30')),Array(7).fill('review'))
 assert.deepEqual(states(projection(occupied,[stay],'2026-12-29')),['review','clear','clear','clear','clear','clear','clear'])
 assert.ok(states(projection(occupied,[])).every(s=>s==='review'))
})
test('invalid active stay dates require review, and valid known bookings remain visible',()=>{
 const invalid={...booking,id:'invalid',arrival_date:'2026-12-99'}
 assert.ok(states(projection(room,[invalid])).every(s=>s==='review'))
 assert.deepEqual(states(projection(room,[booking,invalid])),['review','reserved','reserved','reserved','review','review','review'])
 assert.equal(calendarIntersects(invalid,dates),true)
})
test('unknown occupancy and clear days keep separate clickable date targets',()=>{
 const rows=projection(room,[])
 assert.equal(rows.length,7)
 assert.ok(rows.every(s=>s.state==='clear'&&s.length===1))
})

import {monthDates,shiftPlanningMonth,fixedRateLabel,groupCalendarRooms,scheduledCounts} from './frontOfficeCalendar.ts'
test('monthly planner uses actual days including February and changes years safely',()=>{
 assert.equal(monthDates('2028-02-14').length,29)
 assert.equal(monthDates('2027-02-01').length,28)
 assert.equal(monthDates('2026-12-30').length,31)
 assert.equal(shiftPlanningMonth('2026-12-31',1),'2027-01-01')
 assert.equal(shiftPlanningMonth('2027-01-01',-1),'2026-12-01')
})
test('room groups preserve categories and count scheduled nights independently of collapse or pagination',()=>{
 const other={...room,id:'r2',number:'102',room_type:'suite',status:'out_of_order'}
 const rows=buildReservationCalendar([{...room,room_type:'standard'},other],[booking],dates,'2026-12-29')
 const groups=groupCalendarRooms(rows,[{id:'standard',name:'Standard Double'},{id:'suite',name:'Executive Suite'}])
 assert.equal(groups.length,2)
 assert.deepEqual(scheduledCounts(rows,7)[1],{clear:0,booked:1,review:0,blocked:1})
 assert.deepEqual(scheduledCounts(rows,7)[4],{clear:1,booked:0,review:0,blocked:1})
})
test('fixed rate indications never guess from absent, inactive, expired or unrelated plans',()=>{
 const plan={id:'one',room_type:'standard',gross:'118000.00',valid_from:'2026-12-01',valid_to:'2026-12-31',active:true}
 assert.equal(fixedRateLabel([plan],'standard','2026-12-31'),'UGX 118,000')
 assert.equal(fixedRateLabel([plan],'standard','2027-01-01'),null)
 assert.equal(fixedRateLabel([plan],'suite','2026-12-31'),null)
 assert.equal(fixedRateLabel([{...plan,active:false}],'standard','2026-12-31'),null)
 assert.equal(fixedRateLabel([plan,{...plan,id:'two',gross:'130000'}],'standard','2026-12-31'),'From UGX 118,000')
})
