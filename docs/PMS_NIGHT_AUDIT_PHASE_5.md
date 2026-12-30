# Front Office Phase 5 — Night Audit Centre

## Who does what

| Role | Responsibilities |
| --- | --- |
| Front Office Manager | Review the property-scoped completed-date guest exceptions, reservation register, outstanding folios and outlet/till evidence. Correct operational exceptions through the authorized reservation, checkout, and housekeeping workflows. Read and export audit snapshots; cannot submit or approve the hotel's financial audit. |
| Financial Manager | Prepare completed room-night drafts in Night Audit Preparation, independently reconcile source documents with the posted GL, and submit a fresh audit with evidence. Existing journal preparation/approval/posting rules still apply. |
| General Manager | Independently review the exact submitted reconciliation, including outlet variances. Record the approval or rejection note. Close only the next sequential completed local date when all server clearance checks still pass. |
| Receptionist, Reservations Agent, other operational roles | Resolve cases only in assigned workspaces according to existing permissions. No hotel night-audit submission or closure. |
| Retail workspace / technical administrator | Not authorized for a hotel audit. No changes to supermarket business-date or POS procedures. |

## How the daily workflow works

1. Hotel Billing → **Hotel Night Audit**. See the current local transaction date, next reconciliation date, last closed date and number of completed dates due. The next audit date is server-selected, not typed by an operator.
2. Review the exception queue. Overdue reserved arrivals are **possible no-shows**, not automatically classified or charged. Resolve them through authorized reservation operations; do not cancel deposits or force checkout here. Actual stays beyond contracted departure, dates without verified departure, missing room nights and pending journals remain evidence blockers.
3. Reconcile Accommodation and native POS outlet gross/net/tax, excluding deposits, clearing applications and double-counted room charges. The posted GL department register uses recorded reporting-department attribution/splits; explicitly identifies unallocated revenue. It is not a guessed HR department report. All internal GL revenue is separate from the native source totals.
4. Check physical till counts. Opening float and advances are not sales. Missing counts are unknown, not zero. Nonzero shortages and overages are shown separately. A nonzero variance must agree with the immutable native outlet closure's cashier movement/count/note record and must have an independent reviewer; missing or inconsistent evidence blocks the audit. No automatic payout, variance posting or journal approval occurs.
5. Review posted outstanding guest folios as of the cutoff; an active guest's balance is not itself a checkout blocker for today's audit. Resolve unsupported or corrupt amounts. The balance report is not a promise of independent bank/AR reconciliation.
6. Finance submits a fresh snapshot with evidence. GM approves or rejects in the review dialog. The backend recomputes source evidence and fingerprint under the existing property lock and rejects a changed or blocked snapshot.
7. Only approval advances the **next reconciliation date**, locks the closed date for existing internal ledger controls and retains the reviewed snapshot. Today’s operational transactions still use their existing local calendar dates. This is not a new property-wide transaction-clock override. A global 24-hour business clock would require coordinated changes to POS, reservation, inventory, payments, taxes, reports and historical data migration; do not silently apply it as part of this release.
8. Download the management CSV from current or saved audit. All totals are computed from the full source set. Individual evidence registers show at most 200 rows, with count and shown count; the snapshot digest includes all reconciled detail, not just displayed rows. Older snapshots lacking Phase 5 evidence remain immutable and explicitly show unavailable advanced registers. An outstanding pre-upgrade submission whose fingerprint changed must be rejected and prepared again.

The backend, permissions and routes are additive; no new database migration or posting engine. Northflank CI stays on and CD off; validate with authorized training-property data before rollout. EFRIS remains outside this phase. No automatic closure, cash count, payment or journal posting.
