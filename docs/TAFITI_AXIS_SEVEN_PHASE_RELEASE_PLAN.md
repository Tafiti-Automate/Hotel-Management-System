# Tafiti AXIS seven-phase release and acceptance plan
Baseline: 8fe35c28, 14 Dec 2026, GitHub CI green (645 backend tests). This is a living release gate, not a certification. Preserve production data; no reseeding, automatic enabling of unapproved payment policies, or fabricated transactions.

| Phase | Workstream | Acceptance gate |
|---|---|---|
| 1 | Stabilisation: POS reports, stocktake corrections/exports, asset receipt acquisition, legacy sales integrity | Real role-based UI, stock ledger and GL reconciliation; PostgreSQL concurrency; deployed SHA and migration/restore evidence |
| 2 | Complete PMS: rate plans, accommodation charge snapshots, folio subledger, deposit application, guest settlement, checkout, business-date night audit, group/corporate reservations | One reservation through posted charges and zero settled balance, duplicate-night prevention, pending POS/deposit blockers, room release and dirty status, independent approval and period locks |
| 3 | POS settlement: cash, verified electronic tenders, split tenders, item-level returns | Provider-confirmed idempotent settlement, stock/COGS/GL exactly once, original tax and cost snapshots, refunds and disposition, till vs electronic reconciliation |
| 4 | Supporting hotel operations | Housekeeping tasks/inspection, laundry/linen custody, maintenance tickets and preventive maintenance, minibar, event lifecycle with deposits and final billing |
| 5 | Retail edition | Dedicated barcode basket, packaging units, branch prices/promotions, retail receipts, FEFO, supervisor overrides, returns, shift controls and device validation |
| 6 | Finance completion | AR and bank reconciliation, asset disposal/revaluation, approved tax/fiscal integration, multi-branch consolidation and payroll reconciliation |
| 7 | Production certification | Backup/restore, outage and sync policy, concurrency/load/security, browser accessibility, role journeys and signed acceptance |
 
## Phase 1 first increment
Legacy sale completion validates aggregate base-unit demand, reserves/quarantine, sale amount and payment, active physical store, fiscal periods when configured, and transaction-time WAC snapshots where known. Batch goods fail closed pending FEFO support. API reads and writes are property/store scoped; completed sales and their lines are locked; draft totals recalculate on line deletion. This legacy path still is not a controlled journal-backed retail POS; no financial completeness or retail go-live is implied. Existing stock ledger costs are not backfilled. Other modules unchanged.
 
## Policy dependencies
Finance/client approval: room tariffs, tax and rounding rules, deposit/refund treatment, source/account mappings, retail pricing, receipt numbering/fiscal invoices, provider credentials and settlement confirmation, offline conflict rules. Do not enable payment collection, fiscal integration or production migrations on assumption. Production restore and test hardware require actual infrastructure access.
 
## Evidence per phase
Record commit, automated test links, migration check, test environment, role, source document references, expected/observed quantity and amount, exceptions, acceptance signoff. A green CI run is not witnessed live acceptance. No phase is marked complete merely because a screen or model exists.

Follow-up: ordinary unlabelled GRN receipt layers are reduced FIFO alongside WAC sales. Named lots and expiry/batch-tracked articles remain blocked pending full FEFO and traceability. This is not a historical batch repair.
