# Authenticated workspace visual quality

The shared operational layout must render consistently after a fresh direct login
for every role. A route may not rely on style side effects from another lazy route.

## Foundation migration
- Load the existing department-supply primitives in the application root, before
  theme overrides. Both receiving and departmental/stores workspaces use them.
- Do not add another theme. Use the existing semantic palette. Keep page-specific
  improvements in their owning CSS file and keep screen layout distinct from print.
- Keep the header and footer outside the vertical workspace scrollport. Present labels above values and fields, allow wrapping, and contain wide tables
  in named scrolling regions. Use the existing in-app confirmation before writes.

## Verification
The existing multi-role visual smoke covers desktop/mobile landings. The additional
fresh-session workspace test exercises populated receiving and reservation
workspaces at desktop, tablet and mobile widths, with read-only synthetic API
fixtures. It checks labels, grid geometry, table containment, concealed quantities,
validation, confirmation cancellation, guest filtering and sticky navigation.
Actual browser screenshots are uploaded in CI; do not confuse passing tests with
a manual audit of all populated production routes.

## Release checklist
1. Full frontend build/test suite and visual smoke must pass.
2. Inspect the fresh-session screenshot artifacts and the existing role screenshots.
3. In the isolated hotel installation inspect the procurement, store, receiving,
   front office, finance, HR, housekeeping and F&B workspaces with actual seeded
   records; include supermarket POS and branch switching as regression checks.
4. Keep role permissions, data attribution, ledger/stock logic and printed
   documents unchanged. No migrations or data reset are required by this change.

Further screen-by-screen refinement should use the existing component vocabulary,
not introduce global selectors or change financial workflow rules to improve looks.

## System-wide operational presentation

The follow-on UI release adopts the existing palette and semantic design tokens
for role-specific workspaces, without changing any API authorization, transaction
calculation, inventory posting, approval stage, or printed document.

- Procurement, Finance and stocktaking: readable queue cards, clear current-step
  explanations, confirmed-data counts, form geometry and scrollable registers.
- Hotel front office, F&B, HR and payroll, Housekeeping, Engineering, Laundry,
  Minibar, Events, Recreation and Lost & Found: compact, aligned headers and
  role-appropriate actions. Housekeeping and supporting registers present explicit
  statuses, accessible record detail and required evidence before confirmation.
- Supermarket: consistent till, catalogue, returns, analytics, barcode and device
  workspaces; the actual cash count, trading cutoff, and refund controls are unchanged.
- Administration and reporting: role-labelled search, keyboard access to account
  records, distinct navigation, and the same heading hierarchy.

New `OperationalWorkspace` primitives are deliberately opt-in. The existing
`design-foundation.css` owns the common components; route-owned styles retain
specialized tables, workbenches and layouts. Screen-only styling does not affect
the existing GRN, payslip, or receipt print output.

### Authenticated visual coverage

The `Authenticated role layout audit` GitHub Actions workflow uses a fresh,
disposable SQLite database with real Django role templates, synthetic work
records and synthetic credentials (not production accounts). The browser signs in
through the actual Next.js session/proxy, follows the authorized sidebar, checks
every role's landing page, role-sensitive workbenches, and representative distinct
authorized menu routes at 1440, 820 and 390 pixels. It captures screenshots and
JSON evidence, checks workspace/viewport overflow and shared queue/header geometry,
and rejects unexpected writes or runtime/server failures. It is not a substitute
for real-client acceptance, large production datasets, peripheral tests or fiscal
compliance. Review the uploaded screenshots before deploying. No migration is
introduced by this UI release.
