# Food & beverage presentation release

Production UI, using existing hotel roles and server records. No new demo page,
hard-coded dishes or prices, role simulation, mock payment, AI branding, or
external image assets are installed.

- Cost Controller: grid/list catalogue, scoped category and subcategory groups,
  availability register, slide-in item editor, optional registered photographs,
  recipe pricing guidance and immutable field-change history. Images are
  compact server-reencoded JPEG thumbnails with metadata stripped; no third
  party URLs. Photos are loaded separately on demand through the authorized
  property/outlet API; no image bytes in list or audit data. Blank photos use
  a neutral icon. Existing recipe creation/publishing, price snapshot, stock
  estimates and optimistic write validation remain authoritative.
- Waiter, bartender and Bar Supervisor: actual outlet floor plan, real active
  tables, status filters, seats and open checks. Request bill is a service
  marker, not a bill lock or financial transaction; updates remain possible
  and final pricing is verified by existing settlement preflight. New explicit
  requests on settled table checks can be cleared by an assigned operator before
  the next seating. Historical settled checks without a marker keep existing
  availability. State changes are atomic and auditable. Cashiers continue using
  existing settlement workflow. Native cash/account settlement and ingredient
  depletion are not reimplemented. Food modifiers continue to use existing
  separately priced and costed menu lines or kitchen notes; no invented add-on
  pricing or stock logic is introduced.
- Bar Supervisor and F&B Manager: configured table cards and existing scoped
  table creation/editing, restaurant reservation and membership actions.
- Chef: existing password and role/outlet controlled KOT progression, clearer
  cards. Room service: existing kitchen readiness, confirmed delivery and
  eligible folio settlement, with clearer progress. Front desk/finance folio
  summaries use server-posted amounts and existing checkout blockers.

## Rollout

The additive hospitality migration `0038_fb_presentation` adds blank metadata
and nullable service timestamps only. No existing table, recipe, stock,
customer or accounting values are rewritten. Before deploying to Northflank:
backup, review migration plan, migrate backend first, deploy matching backend
and frontend. No synthetic seed commands against production. The frontend was
updated to Next 16.5.2 and the shared photo decoder to Pillow 13.x to address
previously identified security updates; the separate full security PR still
contains additional hardening that requires its own review.

Client acceptance: authorized Cost Controller uploads a real dish photograph;
verify it appears only for assigned POS staff on that outlet; request and settle
a restaurant bill; clear the table; room service through matched folio, verified
settlement and checkout. Test scanners/printers/tablets with actual staff
separately. Do not post fictional transactions in live data.
