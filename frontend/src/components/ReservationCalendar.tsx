import { useMemo, useState, type CSSProperties } from 'react'
import type { Row } from '../lib/data'
import { guestLabel, roomState, roomStateLabel, roomTypeLabel } from '../features/shared/frontOfficeExperience'
import { activeCalendarReservation, buildReservationCalendar, calendarDates, calendarIntersects, shiftCalendarDate, validCalendarDate, type CalendarSpan, type CalendarSegment } from '../features/shared/frontOfficeCalendar'

const text = (value: unknown) => String(value ?? '').trim()
const heading = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const weekday = new Intl.DateTimeFormat('en-GB', { weekday: 'short', timeZone: 'UTC' })
const format = (date: string, formatter = heading) => formatter.format(new Date(date + 'T00:00:00Z'))

type Props = {
  rooms: Row[]; types: Row[]; reservations: Row[]; guests: Row[]
  ready: boolean; refreshing: boolean; today: string
  onReview?: (reservation: Row) => void
  onBook?: (room: Row, arrival: string, departure: string) => void
}

export default function ReservationCalendar({ rooms, types, reservations, guests, ready, refreshing, today, onReview, onBook }: Props) {
  const [start, setStart] = useState(today)
  const [span, setSpan] = useState<CalendarSpan>(14)
  const [floor, setFloor] = useState('')
  const [type, setType] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const dates = useMemo(() => calendarDates(start, span), [start, span])
  const floors = useMemo(() => [...new Set(rooms.map(room => text(room.floor) || 'Unspecified'))].sort((a,b) => a.localeCompare(b, undefined, { numeric: true })), [rooms])
  const typesById = useMemo(() => new Map(types.map(row => [text(row.id), row])), [types])
  const guestsById = useMemo(() => new Map(guests.map(row => [text(row.id), row])), [guests])
  const roomIds = useMemo(() => new Set(rooms.map(room => text(room.id))), [rooms])
  const filteredRooms = useMemo(() => rooms.filter(room => (!floor || (text(room.floor) || 'Unspecified') === floor) && (!type || text(room.room_type) === type) && text(room.number).toLowerCase().includes(query.trim().toLowerCase())).sort((a,b) => text(a.number).localeCompare(text(b.number), undefined, { numeric: true })), [rooms, floor, type, query])
  const pageSize = 25
  const totalPages = Math.max(1, Math.ceil(filteredRooms.length / pageSize))
  const currentPage = Math.min(page, totalPages)
  const rows = useMemo(() => buildReservationCalendar(filteredRooms.slice((currentPage-1)*pageSize, currentPage*pageSize), reservations, dates, today), [filteredRooms, currentPage, reservations, dates, today])
  const unassigned = reservations.filter(row => activeCalendarReservation(row) && !roomIds.has(text(row.room)) && calendarIntersects(row, dates))
  const navigationDisabled = refreshing || !ready
  const label = (segment: CalendarSegment) => segment.reservation ? (segment.state === 'checked_in' ? 'In house' : 'Reserved') : segment.state === 'conflict' ? 'Conflict' : segment.state === 'review' ? 'Review' : 'Unavailable'
  const gridStyle = { '--axis-calendar-days': span } as CSSProperties

  return <section className="hs-panel axis-reservation-calendar" aria-label="Reservation calendar">
    <div className="hs-panel-head"><h2>Reservation calendar</h2><span role="status">{refreshing ? 'Refreshing records…' : ready ? 'Scheduled room nights' : 'Records not verified'}</span></div>
    <div className="hs-panel-body">
      <div className="axis-cal-toolbar">
        <div className="axis-cal-period">
          <button type="button" className="hs-button" disabled={navigationDisabled || start < '0002-01-01'} aria-label="Previous calendar period" onClick={() => setStart(shiftCalendarDate(start, -span))}>‹</button>
          <button type="button" className="hs-button" disabled={navigationDisabled} onClick={() => setStart(today)}>Today</button>
          <button type="button" className="hs-button" disabled={navigationDisabled || start > '9998-12-01'} aria-label="Next calendar period" onClick={() => setStart(shiftCalendarDate(start, span))}>›</button>
          <strong>{format(dates[0])} – {format(dates[dates.length - 1])} {dates[dates.length - 1].slice(0,4)}</strong>
        </div>
        <div className="axis-cal-spans" role="group" aria-label="Calendar period length">
          {([7,14,30] as const).map(value => <button className={'hs-button '+(span===value?'hs-button-primary':'')} type="button" key={value} aria-pressed={span===value} disabled={navigationDisabled} onClick={() => setSpan(value)}>{value} days</button>)}
        </div>
      </div>
      <div className="axis-cal-filters">
        <label>Start date<input type="date" value={start} min="0002-01-01" max="9998-12-01" disabled={navigationDisabled} onChange={event => { const value=event.target.value; if(validCalendarDate(value)&&value>='0002-01-01'&&value<='9998-12-01')setStart(value) }}/></label>
        <label>Search room<input type="search" value={query} placeholder="Room number" disabled={navigationDisabled} onChange={event=>{setQuery(event.target.value);setPage(1)}}/></label>
        <label>Floor<select value={floor} disabled={navigationDisabled} onChange={event=>{setFloor(event.target.value);setPage(1)}}><option value="">All floors</option>{floors.map(value=><option key={value}>{value}</option>)}</select></label>
        <label>Room type<select value={type} disabled={navigationDisabled} onChange={event=>{setType(event.target.value);setPage(1)}}><option value="">All room types</option>{[...typesById.entries()].map(([id,row])=><option key={id} value={id}>{text(row.name)}</option>)}</select></label>
      </div>
      {ready && !refreshing ? <>
        <div className="axis-cal-legend" aria-label="Calendar legend">
          <span data-state="checked_in">In house</span><span data-state="reserved">Reserved</span><span data-state="blocked">Unavailable</span><span data-state="review">Needs review</span><span data-state="conflict">Conflict</span><span data-state="clear">No recorded booking</span>
        </div>
        {!!unassigned.length && <div className="hs-notice hs-notice-info" role="status">{unassigned.length} active {unassigned.length===1?'reservation is':'reservations are'} not linked to a displayed property room in this period. Review the reservation register before allocating rooms.</div>}
        {rows.length ? <div className="axis-cal-scroll" role="region" aria-label="Scrollable room reservation schedule" tabIndex={0}>
          <div className="axis-cal-grid" style={gridStyle} role="table" aria-label="Scheduled reservation nights by room">
            <div className="axis-cal-row axis-cal-header" role="row"><div className="axis-cal-room" role="columnheader">Room</div>{dates.map(date=><div key={date} role="columnheader" data-today={date===today} className="axis-cal-date"><small>{format(date,weekday)}</small><strong>{format(date)}</strong></div>)}</div>
            {rows.map(({room,segments})=><div className="axis-cal-row" role="row" key={text(room.id)}>
              <div className="axis-cal-room" role="rowheader"><strong>{text(room.number)}</strong><small>{roomTypeLabel(room,types)}</small><small>{roomStateLabel[roomState(room)]}</small></div>
              {segments.map(segment=>{
                const date=dates[segment.start]
                const name=segment.reservation?guestLabel(guestsById.get(text(segment.reservation.customer))):''
                const reference=segment.reservation?text(segment.reservation.reference):''
                const description=segment.reservation ? label(segment)+' · '+name+' · '+reference+' · '+text(segment.reservation.arrival_date)+' to '+text(segment.reservation.departure_date) : segment.reason||'No recorded booking'
                const bookable=segment.state==='clear'&&date>=today&&!!onBook&&validCalendarDate(date)
                const reviewable=!!segment.reservation&&!!onReview
                return <div className="axis-cal-cell" role="cell" aria-colspan={segment.length} key={segment.start} style={{gridColumn:'span '+segment.length}} data-state={segment.state} data-today={date===today}>
                  {segment.state==='clear'?bookable?<button type="button" className="axis-cal-empty-button" title="Start a draft; verify availability before saving" aria-label={'Start reservation draft for room '+text(room.number)+' on '+date} onClick={()=>onBook?.(room,date,shiftCalendarDate(date,1))}>+</button>:<span className="axis-cal-empty-mark" aria-label="No recorded booking">–</span>:
                    reviewable?<button type="button" className="axis-cal-bar" title={description} aria-label={description} onClick={()=>onReview?.(segment.reservation!)}><strong>{name}</strong><small>{label(segment)} · {reference}</small></button>:<div className="axis-cal-bar" title={description}><strong>{segment.reservation?name:label(segment)}</strong><small>{segment.reservation?reference:segment.reason}</small></div>}
                </div>
              })}
            </div>)}
          </div>
        </div>:<div className="hs-empty">No property rooms match these filters.</div>}
        <div className="axis-audit-pager"><span>{filteredRooms.length} rooms · Page {currentPage} of {totalPages}</span><div className="hs-inline-actions"><button className="hs-button" type="button" disabled={currentPage<=1} onClick={()=>setPage(currentPage-1)}>Previous rooms</button><button className="hs-button" type="button" disabled={currentPage>=totalPages} onClick={()=>setPage(currentPage+1)}>Next rooms</button></div></div>
      </>:<div className="hs-empty" role="status">{refreshing?'Loading the property schedule…':'The complete room and reservation records could not be verified. Refresh to view the calendar.'}</div>}
      <p className="axis-cal-note">Scheduled nights use the currently assigned room, not historical occupancy. Departure dates are excluded. A blank night is not confirmed availability; verify the full stay and approved rates before saving.</p>
    </div>
  </section>
}
