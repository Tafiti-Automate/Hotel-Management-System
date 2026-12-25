# AXIS shared forms and registers UX

Both hotel and supermarket use the shared master record editor, searchable selects, dense tables and record registers. Preserve actual server permissions, role workflow, VAT and posting controls. No schema migration.

- Shared editor labels now point at fields, required markers reflect known contracts and conditional group/employee context. Validation before each wizard step or save highlights the first invalid field, retains draft values and avoids POST on incomplete/invalid local input. Numeric blanks stay distinct from an explicit zero until save; optional backend defaults and existing business rules retained.
- Searchable choices reject arbitrary typed values rather than silently mapping to a missing record. Existing unchanged legacy values present in the authorized catalogue can be retained, but dependency changes reset the related unit. Employee registration continues to validate property/department/job title by the existing ID-based checks.
- Existing unsaved-change confirmation remains; visible draft/save state and disabled controls during saving; no repeat submission or auto-post.
- Shared search-select filters options as typed without changing the selected record; stale selections get a visible warning. EnterpriseTable shows matching/total/page range, exposes reset and selected counts, and only stable-ID rows are selectable.
- General registers show accurate scoped/filtered counts, named controls, keyboard-accessible Open record buttons, invalid date range feedback and complete filter reset including category context. The shared CSS uses existing theme variables and mobile touch targets.

Verification: focused field/wizard tests; actual hotel and supermarket role login with fictional unit create, required-field rejection before POST, decline discard and verify retained draft, actual save, scoped department search/clear/open, invalid typed supplier and explicit quotation price check. Full regression, authenticated browser, visual and PostgreSQL gates required; physical device and Northflank site acceptance remain separate. No production data was touched.

Actual role-nav screenshots revealed mobile KPI clipping, long navigation labels, a clipped POS management table, and a raw KOT outlet ID. The bundle fixes these with wrapping/two-column cards, readable tables and existing scoped outlet name evidence (read-only serializer field), preserving status transitions. No migration.
