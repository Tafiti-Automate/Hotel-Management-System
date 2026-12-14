# Phase 12F — stability regression, increment 1

## Automated coverage
- Multi-page account reads preserve order and credentials.
- A credential replacement mid-read rejects stale data and prevents further page requests.
- The pagination safety limit rejects partial results.
- Server errors preserve support correlation IDs.
- Identity verification coalesces only within the same session generation AND credential, including cross-tab replacement.
- Existing frontend tests are discovered by npm test; existing CI also runs Django regression and browser smoke checks.

## Release gates (not yet certified)
- CI must pass for this commit (backend, frontend, browser).
- On staging, exercise reception check-in/out, POS sale/void/refund, stock receipt/issue, requisition approvals, accounts posting, and role/branch restrictions with representative data.
- Verify concurrent sessions, offline/slow requests, retry ambiguity, large datasets, and property isolation using controlled fixtures; never inject failures into live client transactions.
- Measure request p95, database query counts, browser responsiveness, and error rates under representative concurrent load. No performance benchmark is claimed by this increment.
- Verify deployment health and migration status before client release. No schema, permissions, production data, or accounting calculations are changed here.
