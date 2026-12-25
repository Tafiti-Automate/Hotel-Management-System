# AXIS system-wide regression gates

Base: production source 89f4940, December 25, 2026. This audit uses fictional records and local/disposable databases only. A production deployment, payment, physical device test, or declaration that every UI form has been exercised is not part of this change.

## Five audit streams

| Stream | Added checks and changes | Gate |
|---|---|---|
| Real role form contracts | Shared catalogue and branch-specific master data, employee and room creation/edit, supplier quotation history, invalid input and dormant article/unit preservation. | Backend suite, explicit PostgreSQL suite, frontend payload tests; [form-level inventory](AXIS_FORM_CONTRACT_AUDIT.md). |
| Stock integrity | Waste author/outlet, posted evidence lock and duplicate-operation recovery; stock request line parent/quantity boundaries. | New token-authenticated tests and frontend retry tests; existing transfer, GRN, return, stock balance and concurrency suites. |
| Financial integrity | Future hires, frozen salary advance plans, cancellation and posting policy; independent mixed-VAT till/GL and exact bank/receivable settlement. | New token/API accounting tests with independently expected amounts and existing ledger, payroll and payment suites. |
| Access and locks | Inactive department access, linked-manager token/role revocation, public guest identity and property/sector scope, locked reservations. | Token API suite, PostgreSQL, and disposable shared-gateway tenant acceptance. |
| Resilience and mobile | In-flight requests bound to tokens, stale credential responses, failed retail quote refresh, hotel walk-in operation retry and double-click handling. | Node tests plus Playwright synthetic mobile/desktop scenarios. |

## Real browser acceptance

The authenticated-browser workflow boots a real Django instance and real Next.js client on loopback, with a separate disposable database and two linked synthetic Cost Controller accounts. It exercises the actual login, workspace switch, create group, duplicate rejection, deactivation and branch isolation in the UI. It complements (does not replace) extensive existing mocked browser screenshots and token/API tests, and is not a live installation.

## Release policy

The materials regression suite, applicable visual checks, gateway acceptance and real authenticated form workflow must run on pull requests targeting `back$front`. CI failures block the release candidate; do not mark all workflows verified merely because GitHub accepted a merge. Independent PostgreSQL checks enforce financial/inventory invariants with actual row locks. Keep the same tested SHA for release and deployment, take a backup before any pending migrations, and verify frontend/backend revisions and health post-deploy.

### Remaining acceptance before claiming full production readiness

- Complete the remaining explicitly listed form-by-role browser cases, particularly exception and negative-input paths; the new master-form API tests exercise UI-shaped payloads but not each DOM control.
- On an approved staging site, test physical scanners, thermal printers, offline network restoration and real mobile browsers; do not post live cash, supplier payments or stock movements in production as tests.
- Confirm payroll recurring/taxable affector semantics and applicable approved statutory/tax policy before altering payroll calculations. No statutory rate changes in this release.
- Confirm deployment backup/restore, actual revisions, pending migrations and operational opening balances; independently reconcile stores, VAT and finance before client-operated rollout.

## Retail cash exact-cent migration

A mixed standard/zero/exempt VAT regression exposed SQLite binary arithmetic in the original retail receipt balance CHECK. Replace it with explicit SQL two-decimal arithmetic and per-field precision requirements; the one-cent imbalance regression remains rejected. The `sales.0008_retail_cash_cent_constraint` migration updates the check constraint without rewriting transaction values. Back up and inspect pending migrations on the intended deployment before controlled activation; confirm the migration and PostgreSQL acceptance on the tested SHA.
