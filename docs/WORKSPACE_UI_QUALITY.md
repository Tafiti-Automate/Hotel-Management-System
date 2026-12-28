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
