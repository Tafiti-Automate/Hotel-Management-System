# Front desk planning views

The existing Front Office Command Centre and Reservations Desk share four selectable planning views. This is a presentation and navigation change, not a separate reservation database.

* **Room status:** the property map uses two-tone room cards, live readiness/occupancy banners, and current guest and posted folio information when authorized. Movement tabs show arrivals, departures, in-house and upcoming reservations as sage guest cards. Clicking a card leads to the existing reservation review; room actions remain in the existing drawer.
* **Reservation calendar:** grouped tape chart, date-range controls, room/guest/reference search, floor and room type filters, and collapsible categories. Header counts are scheduled assigned room nights, not historical occupancy. The number on a category row is the count of rooms with no recorded booking, not verified sellable inventory. Fixed plan indications are obtained from the existing property-scoped billing endpoint only where permitted.
* **Stay timeline:** the same verified assignment projection with angled booking bars, a selected guest-stay drawer, and access to the existing reservation and authorized folio workflows.
* **Monthly planner:** true calendar months (including leap February), compact booking bars, year/month stepping and category counts. The day grid can scroll within the workspace without expanding the page.

New reservations started from blank nights still need full backend availability and rate verification. Neither a blank night nor a status bar is a booking guarantee. Current room blocks are projected as current restrictions, not fabricated future maintenance schedules. The existing backend enforces property/role scope, rate agreement, room readiness, room moves, folios, accounting and check-in/out. No new drag-and-drop writes, invented source tags, guessed amounts, or mock staff schedules are introduced. Unknown folio balances and prices are explicitly unverified. No database migration or changes to the supermarket are needed.

Validation: the existing front-office browser rehearsal covers the four views, group collapse, month boundaries, folio drawer access, booking draft checks, and responsive overflow using synthetic API responses.
