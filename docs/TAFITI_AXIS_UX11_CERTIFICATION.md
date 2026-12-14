# Tafiti AXIS UX11 — evidence-based release assessment
Date: 2026-12-14. Baseline bc58b8b70f9771a9cd4975fdcf3d3e398c05bbbf.
UX09 system and browser CI passed. UX10 browser run 49318864761 failed at TypeScript build: ConnectionNotice called refreshData with an argument although the public context method takes none. This change corrects that call; verify new CI before relying on recovery. No production records changed.

## Automated evidence
Existing smoke checks cover login, Cost Controller and Security Centre desktop/tablet/mobile and light/dark, navigation icons, CSS theme and motion configuration, supplier quote view, security fail-closed behavior and mobile connection loss/recovery. UX11 extends synthetic browser coverage to ten representative staff roles on desktop/mobile; empty mock API responses test initial route rendering, not successful transaction flows. Adds axe-core automated WCAG-tagged scan findings and JSON evidence from navigation timing, FCP where available, observed layout-shift window, long tasks, idle frame interval p95, horizontal overflow and unmapped icons. Evidence is uploaded even on test failure where possible. Automated accessibility findings are report-only to establish a remediation baseline; they do not indicate WCAG compliance. Idle frame cadence is not scrolling FPS, input responsiveness or INP; navigation measurements include mock data and CI hardware, not hotel internet/server performance. No pass score or measured results claimed before CI artifacts exist.

## Acceptance matrix (all pending witnessed verification)
| Workflow | Required evidence |
|---|---|
| POS | Real scanner/device, rapid item input, pending/confirmed line distinction, split payment/receipt, network interruption recovery, duplicate protection. |
| Reception | Dates change during availability check, assignment, check-in, folio/checkout, cancellation; role access. |
| Procurement/stores | Search, pagination, document drawer focus restoration, approval, receipt and stock issue; 50k representative catalogue/ledger benchmark. |
| Finance | Full report/export/print totals, no false zeros, approval, posting and source reconciliation; client Chart of Accounts approval. |
| HR/payroll | Private profile permissions, payroll full totals and print, task and leave flows. |
| Housekeeping/support | Task assignments, inspection, maintenance and lost property, mobile touch operation. |
| Accessibility | Keyboard-only and screen reader journeys, zoom/reflow, contrast, focus visible/not obscured, manual WCAG 2.2 AA review. |
| Resilience | Actual unstable connection, failed writes, refresh, session isolation; no offline settlement claim. |
| Performance | Measure p50/p95 input-to-feedback, API read/write, workspace switch, scrolling frame times and device/network conditions. Targets: local feedback <100ms, cached transitions <200ms, no avoidable state loss, 60fps where device permits. |
| Deployment | Confirm deployed SHA, migrations, actual role credentials, backup and rollback, sign-off. |

## Decision
UX11 is an automated assessment foundation, not production certification. Resolve build failures and observed defects, examine screenshots/evidence, then run witnessed hotel workflows on representative devices and backend. Finance Phase 6J P0 accounting completeness and client sign-off remain distinct production gates. No fabricated benchmark, market ranking, or blanket accessibility compliance claim.
