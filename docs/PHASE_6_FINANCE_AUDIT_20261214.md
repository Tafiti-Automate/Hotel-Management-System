# Phase 6J — Finance integration audit and release gates
Date: 2026-12-14. Audited baseline fcfb8179b9882c466b5de31ff5d76c92c0b76746.
Evidence: https://github.com/Tafiti-Automate/Hotel-Management-System/actions/runs/49296267053 — backend job 151676388120: 695 passed, 379 warnings, model check clean, makemigrations --check no changes. Frontend job 151676387683: typecheck, tests and build passed. These are CI test environment results, not client acceptance or a verified production deployment.

## Cross-module issue fixed in this increment
Hotel night audit locks all native GL preparation and posting for that business date. Payroll accrual and sequential depreciation are prepared after the month ends but are dated the last day of that month. Closing that date first would block both, and the financial close cannot proceed without them. The shared month-end accrual readiness checks finalized payroll and posted accrual linkage, source fingerprint and relevant depreciation evidence before the last-day night audit can be submitted or confirmed. The fiscal close also waits for the activated daily night-audit sequence through cutoff. Existing legacy properties without night-audit records remain on the existing monthly close path. Existing closed dates are not reopened; correction of a previously locked date requires a separately approved workflow. Current active payroll profiles require a payroll period; historic profile applicability is not independently reconstructed. This is conservative; Finance/HR must finalize actual payroll before closing the last business date. No rates or accounting balances changed.

## Audit findings and required gates (not a production certificate)
| Area | Verified implementation | Remaining go-live gate |
|---|---|---|
| COA and operational mapping | XLS/XLSX staging and independent approval; native mapping revisions | Import the client's actual signed workbook in test, reconcile opening TB, explicitly verify tax and all account classes. |
| GL/statements | Double entry, source-key uniqueness, independent posting and posted-only reports | Verify signed opening, independent source totals, actual balance sheet/P&L/cash flow tie-out and unsupported journals. |
| AR | Native posted folio/POS/member/event charge register and receipt applications | Opening customer allocations, complete AR account universe, credit notes/write-offs, grouped receipts, refunds. |
| AP | Three-way match, supplier credits, released vs posted payment, operational snapshot | Complete native invoice/credit/payment linkage; reconcile supplier detail to GL incl. opening AP. |
| Inventory | WAC evidence, month-end counts, valuation, GRNI and mapped export | Reconcile all receiving, supplier returns, consumption, waste and counts to native GL; never post both native POS COGS and exported COGS. |
| Bank | CSV/XLSX, matching, outstanding items, independent confirmation and digest | Actual bank/cash classification, grouped matching, opening reconciling items, correction policy, payment proof. |
| Assets | Acquisition, depreciation, disposal and mapped reconciliation | Revaluation, impairment, physical counts/transfers, reversal policy, taxable sales and mid-month treatment. |
| Payroll | Approved HR snapshot and departmental GL accrual | Actual payroll payment batch and remittance allocations; approved statutory treatment, employee advance tie-out. |
| Profitability | Posted GL, MTD/YTD, detailed schedules, approved budgets, payroll coverage | Signed mapping incl. ambiguous schedules, laundry/cafeteria charge-outs, actual workbook parity. |
| Event | Advance liabilities and posted POS allocations | Refunds/cancellation, unused advance resolution, venue packages, standalone invoices. Do not activate event collections until resolution workflow approved. |
| Closing | Independent month review and existing fiscal lock | Full cross-source reconciliation, controlled corrections, annual close and inter-property eliminations. |
| Fiscal | No certified statutory/fiscal connector in this baseline | Finance/client approved tax and invoice policy, fiscal integration verification and production credentials. |

## Prioritized remediation
P0 before client financial go-live: native AP and inventory-to-GL source bridge (including overlap with POS COGS), signed opening and mapping, event refund/cancellation, full period/adjustment policy and witnessed source-to-report reconciliation. P1: payroll payments/remittances, customer adjustments and grouped payment allocation, bank matching exceptions, asset lifecycle improvements. P2: annual close, consolidation with approved intercompany elimination, remaining reporting enhancements. No unapproved postings or data resets.

## Phase 7 acceptance evidence (must be observed, not pre-marked passed)
1. Deployment: record SHA, actual migration check, database backup/restore drill, rollback, PostgreSQL concurrent writes/locking and audit logs.
2. Role journeys: procurement request through receipt/invoice/payment and ledger; PMS reservation through settled checkout and night audit; POS shift through reconciled close; bank statement matching; payroll through payment and GL; asset acquisition through disposal; actual monthly inventory and financial closing.
3. Source-to-ledger control: compare independent opening and closing TB, AP/AR detail, inventory/COGS, receipts, tax, payroll and bank reconciliation at same cutoff; verify every source posted exactly once and no duplicates across export/native paths.
4. UI/security: browser checks for assigned staff roles, property isolation, session/permissions, error handling, accessibility, actual receipt printers and client devices.
5. Finance and GM sign-off: record observed values, screenshots/source references, deviations and decision; unresolved P0 blocks financial go-live. CI alone does not pass these gates.
