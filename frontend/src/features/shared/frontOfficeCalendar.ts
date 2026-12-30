import type { Row } from '../../lib/data'

const text = (value: unknown) => String(value ?? '').trim()
const DAY = 86400000
export type CalendarSpan = 7 | 14 | 30
export type CalendarState = 'reserved' | 'checked_in' | 'clear' | 'blocked' | 'conflict' | 'review'
export type CalendarSegment = { start: number; length: number; state: CalendarState; reservation?: Row; reason?: string }
export type CalendarRoom = { room: Row; segments: CalendarSegment[] }

export function validCalendarDate(value: unknown): value is string {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const time = Date.parse(value + 'T00:00:00Z')
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value
}

export function shiftCalendarDate(date: string, days: number): string {
  if (!validCalendarDate(date) || !Number.isInteger(days)) throw new RangeError('Invalid calendar date')
  const result = new Date(Date.parse(date + 'T00:00:00Z') + days * DAY).toISOString().slice(0, 10)
  if (!validCalendarDate(result)) throw new RangeError('Calendar date outside supported range')
  return result
}

export function calendarDates(start: string, span: CalendarSpan): string[] {
  return Array.from({ length: span }, (_, i) => shiftCalendarDate(start, i))
}

export function activeCalendarReservation(row: Row): boolean {
  return row.status === 'reserved' || row.status === 'checked_in'
}

function validStay(row: Row): boolean {
  return validCalendarDate(row.arrival_date) && validCalendarDate(row.departure_date) && row.arrival_date < row.departure_date
}

export function calendarIntersects(row: Row, dates: string[]): boolean {
  if (!activeCalendarReservation(row) || !dates.length) return false
  if (!validStay(row)) return true // cannot safely exclude an incomplete active stay
  return row.arrival_date <= dates[dates.length - 1] && row.departure_date > dates[0]
}

/** Projection of current assignments and scheduled nights, never an availability decision.
 * Departure is exclusive: a booking ending on December 31 does not occupy that night.
 * Existing, unresolved in-house stays and invalid records require review, never guessed dates.
 */
export function buildReservationCalendar(rooms: Row[], reservations: Row[], dates: string[], today: string): CalendarRoom[] {
  const assignments = new Map<string, Row[]>()
  for (const row of reservations) {
    if (!activeCalendarReservation(row)) continue
    const id = text(row.room)
    if (!id) continue
    const list = assignments.get(id) ?? []
    list.push(row)
    assignments.set(id, list)
  }
  return rooms.map(room => {
    const assigned = assignments.get(text(room.id)) ?? []
    const invalid = assigned.some(row => !validStay(row))
    const outOfService = room.is_active !== true || room.status === 'out_of_order' || !['vacant', 'occupied'].includes(room.status)
    const orphanOccupancy = room.status === 'occupied' && !assigned.some(row => row.status === 'checked_in')
    const segments: CalendarSegment[] = []
    for (const [index, date] of dates.entries()) {
      const overlaps = assigned.filter(row => validStay(row) && row.arrival_date <= date && date < row.departure_date)
      const overdue = assigned.some(row => row.status === 'checked_in' && validStay(row) && row.departure_date < today && date >= row.departure_date)
      const due = assigned.some(row => row.status === 'checked_in' && validStay(row) && row.departure_date === today && date === today)
      let cell: CalendarSegment
      if (overlaps.length > 1) cell = { start: index, length: 1, state: 'conflict', reason: 'Overlapping active reservations' }
      else if (overlaps.length === 1) cell = { start: index, length: 1, state: overlaps[0].status, reservation: overlaps[0] }
      else if (invalid || overdue || due || orphanOccupancy) cell = { start: index, length: 1, state: 'review', reason: invalid ? 'Incomplete stay dates' : overdue ? 'Overdue in-house stay' : due ? 'Checkout not yet recorded' : 'Occupied without a matched stay' }
      else if (outOfService) cell = { start: index, length: 1, state: 'blocked', reason: room.is_active !== true ? 'Room inactive or unverified' : 'Current room condition prevents a booking draft' }
      else cell = { start: index, length: 1, state: 'clear' }
      const previous = segments[segments.length - 1]
      // Keep a separate target for every empty night. Merge labelled bars only.
      if (previous && cell.state !== 'clear' && previous.state === cell.state && previous.reservation === cell.reservation && previous.reason === cell.reason) previous.length++
      else segments.push(cell)
    }
    return { room, segments }
  })
}

export type PlanningView = 'status' | 'calendar' | 'timeline' | 'planner'
export type CalendarMode = Exclude<PlanningView, 'status'>
export type CalendarRate = { id: string; room_type?: string; gross: string; valid_from: string; valid_to: string; active: boolean }

export function monthDates(date: string): string[] {
  if (!validCalendarDate(date)) throw new RangeError('Invalid month')
  const start = date.slice(0, 7) + '-01'
  const result: string[] = []
  for (let i = 0; i < 31; i++) {
    const next = shiftCalendarDate(start, i)
    if (next.slice(0, 7) !== start.slice(0, 7)) break
    result.push(next)
  }
  return result
}
export function shiftPlanningMonth(date: string, delta: number): string {
  if (!validCalendarDate(date) || !Number.isInteger(delta)) throw new RangeError('Invalid month')
  const current = new Date(date.slice(0, 7) + '-01T00:00:00Z')
  current.setUTCMonth(current.getUTCMonth() + delta)
  const result = current.toISOString().slice(0, 10)
  if (!validCalendarDate(result)) throw new RangeError('Invalid month')
  return result
}

// Only fixed, active plans returned by the authorized billing endpoint.
// Multiple eligible prices are indicated as options, never presented as a quote.
export function fixedRateLabel(plans: CalendarRate[], roomType: unknown, date: string) {
  if (!text(roomType) || !validCalendarDate(date)) return null
  const prices = [...new Set(plans.filter(p => p.active === true && text(p.room_type) === text(roomType) &&
    validCalendarDate(p.valid_from) && validCalendarDate(p.valid_to) && p.valid_from <= date && p.valid_to >= date &&
    text(p.gross) !== '' && Number.isFinite(Number(p.gross)) && Number(p.gross) > 0).map(p => Number(p.gross)))].sort((a,b)=>a-b)
  const currency = (n: number) => n.toLocaleString('en-UG', { maximumFractionDigits: 2 })
  return prices.length === 1 ? 'UGX ' + currency(prices[0]) : prices.length > 1 ? 'From UGX ' + currency(prices[0]) : null
}

export function groupCalendarRooms(rows: CalendarRoom[], types: Row[]) {
  const groups = new Map<string, { id: string; name: string; rooms: CalendarRoom[] }>()
  for (const row of rows) {
    const id = text(row.room.room_type) || 'unclassified'
    const name = text(types.find(type => text(type.id) === id)?.name) || 'Room type unavailable'
    if (!groups.has(id)) groups.set(id, { id, name, rooms: [] })
    groups.get(id)!.rooms.push(row)
  }
  return [...groups.values()].sort((a,b)=>a.name.localeCompare(b.name)||a.id.localeCompare(b.id))
}

export function scheduledCounts(rooms: CalendarRoom[], days: number) {
  const counts = Array.from({length:days},()=>({clear:0,booked:0,review:0,blocked:0}))
  for (const room of rooms) for (const segment of room.segments) {
    for(let i=segment.start;i<segment.start+segment.length;i++){
      if(!counts[i]) continue
      if(segment.state==='clear') counts[i].clear++
      else if(segment.state==='reserved'||segment.state==='checked_in') counts[i].booked++
      else if(segment.state==='blocked') counts[i].blocked++
      else counts[i].review++
    }
  }
  return counts
}
