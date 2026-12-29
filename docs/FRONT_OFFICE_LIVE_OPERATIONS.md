# Front Office live operations workspace

This release reorganizes the Front Office Manager and shared Reception/Reservations Agent workspace without changing booking, housekeeping, financial authorization, or posting logic.

- Today's arrivals include late eligible arrivals; due departures include outstanding overdue stays. Historical records appear only when explicitly selected. The compact five-column desktop metrics adapt to smaller screens and filter the live queues or room board.
- Room cards show the configured room type, one clear status badge, and a current registered guest where available. Filters support multiple states. Room readiness is **not** date-specific availability; booking always performs the existing availability check. Current occupancy excludes inactive/out-of-order rooms; it is not a financial occupancy/ADR measure.
- New reservations and walk-ins use the existing guest registration and reservation workflow. A selected room is only preselected once availability is verified. Reception and management check in eligible bookings with confirmation; Reservations Agents can book but do not receive check-in actions.
- Managers may select pending arrivals for authorized audited room assignment, room moves or condition changes. Existing server-side property, capacity, maintenance, occupancy and reason checks remain authoritative.
- Folio balances are sourced from the existing accommodation billing endpoint and joined to the authorized folio ID. Unknown amounts do not appear as zero, and a zero posted balance with blockers is not checkout clearance. Checkout continues through Accommodation Billing with all existing settlement checks; no new payment or checkout endpoint was introduced.
- Older missing guest profile names are shown as unavailable rather than fabricated. Creating a reservation still requires a registered guest.
- Historical trends move into Front Office Reports, and the shell shows the property date with fiscal-period information separately. No migrations, deployment settings or new privileges.

Verification: frontend unit suite and typecheck; isolated browser coverage for manager, receptionist and reservations agent at desktop, tablet and mobile widths (fictional data); CI includes the existing authenticated role-layout audit. The production hotel remains untouched until the release is reviewed and deployed.
