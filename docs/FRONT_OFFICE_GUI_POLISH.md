# Front Office GUI polish

Preserves the existing AXIS green, gold and white brand and current property/role permissions.

- **Group reservations:** select dates, rooms, guests and rates; the returned verified quote replaces the long form with a compact stay summary. Edit explicitly to invalidate/recalculate the quote without losing selections. No change to the quote fingerprint or atomic confirmation rules.
- **Corporate/rate profiles:** read the existing register first and open add forms only when needed. Dated rate terms, retirement controls and negotiated package description remain as before.
- **Billing windows:** divide the long page into Payers, Route charges and Settlement. Existing payer statements are visible first; optional create-window form opens on demand. Selecting another folio resets the stage. The same exact allocation, authority, verified settlement and approval controls apply.
- **Tables:** retain real desktop table semantics; on small screens each front-office row becomes a labelled card without hiding any column. Large report registers keep their existing scrolling, exports, and row-level details with a mobile browsing hint and keyboard-accessible scroll region.
- **Navigation:** divide Front Office menu into task groups; collapse secondary sections for management by default, always reveal the active group, and provide a search over only permitted menus. Hidden off-canvas mobile navigation is inert and supports Escape. 
- **Typography:** Supplier Quotations uses the system sans-serif/Inter family rather than an isolated serif override.

No backend, tenant, purchasing, accounting or permission changes. Browser acceptance uses synthetic role accounts on desktop/mobile, checks menu search, quote editing and preserved selection, progressive disclosure, split routing and the settlement handoff, labels and page overflow.