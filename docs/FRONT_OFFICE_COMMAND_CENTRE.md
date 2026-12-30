# Front Office Command Centre — reservation calendar

The manager dashboard now exposes a role-filtered operations shortcut strip and a room status / reservation calendar switcher. Receptionists and reservation agents use the same calendar inside Reservations Desk. The room status board stays the default because it describes current readiness rather than date-specific availability.

The calendar supports seven-, fourteen- and thirty-day ranges, direct date selection, floor/type/room filters, paginated room rows, local horizontal scrolling and current-date highlighting. Its bars show active native reservation records assigned to the displayed room, with exclusive departure boundaries. Cancelled and checked-out records do not consume scheduled inventory; historical occupancy is not reconstructed from present-day room assignments. Current unavailable rooms, overlaps, malformed stay dates, overdue stays and unmatched occupancy have explicit states. An unassigned active booking count directs the user back to the reservation register.

A blank night means no active assigned reservation is visible in the retrieved records, not confirmed saleable inventory. Selecting a blank future night starts a one-night draft in the existing Reservations Desk with preferred room and dates. It does not select an available room, book inventory or change the database. Availability and approved rates must be independently verified through the existing server endpoints before saving. Changes to the dates invalidate existing availability evidence. Existing backend validation, permissions, room conditions, financial approval and settlement rules remain unchanged.

Calendar retrieval fails closed if complete room and reservation records are not verified or are refreshing. No new endpoint, database migration, integration or deployment configuration is introduced.

## Verification
- Unit tests validate date math, clipping, mutually exclusive departure, adjacent stays, conflicts, cancellations, inactive and out-of-order rooms, invalid dates, and unresolved stays.
- The existing synthetic front-office browser rehearsal additionally checks calendar periods and viewport containment, selects a future room/date, checks the draft dates and mandatory availability, and cancels without writes across manager, receptionist and reservation-agent roles.
- A live property rehearsal is still required after deployment; the implementation does not create test data or change the live property date.
