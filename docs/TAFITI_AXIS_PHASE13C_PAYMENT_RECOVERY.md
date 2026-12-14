# Phase 13C — electronic payment and recovery assurance

## Payment safety
The MTN integration uses authenticated status polling; no inbound payment callback is trusted or implemented by this increment. An uncertain collection must remain held; do not send a replacement collection or accept cash while outcome is unknown. Authenticated success must match request ID, currency, amount, payer and a unique financial reference, then undergo independent evidence matching. The provider-status error path now reloads the persisted attempt so a concurrent successful poll is not hidden by a stale response.

Tests mock all provider requests: uncertain dispatch, duplicate start rejection, cash hold, independent review rejection before success, amount mismatch, later matching authenticated status, terminal status retry, and no cash/stock/GL side effects before settlement. A separate PostgreSQL race verifies one cash refund payout, one journal and no stock restoration. No real provider calls, refunds or database changes in production.

## Disaster recovery drill — staging only
- Inventory the database, object/media storage, encrypted secrets/configuration, deployment version, and external payment evidence. Confirm backup timestamps, retention, access controls and encryption.
- Initial proposed objectives: RPO <= 15 minutes and RTO <= 2 hours, subject to client approval, provider features and measured restore drills.
- Have the authorized operator restore a recent PostgreSQL backup into a separate disposable environment with outbound payment dispatch, email/SMS and scheduled jobs disabled. Do not restore over production. Use masked data where possible; protect backup files.
- Verify migration consistency, row counts and application startup; compare dated trial balance, cash flows, till summaries, receipts, outstanding receivables and stock totals against the backup-time reference. Check independent property access and immutable evidence links.
- For unknown/pending payments, use read-only authenticated provider status and Finance review before allowing any new collection. Never replay financial POSTs automatically. Reconcile provider statements and original transaction IDs; handle discrepancies through approved adjustments.
- Record backup timestamp, restore start/end, tested commit, actual RPO/RTO, discrepancies, sign-off and destruction of disposable test data. A successful backup job alone is not restore evidence.

No production backup configuration, actual restore, callback integration, electronic settlement race or recovery objective is certified. Existing PostgreSQL tests still need confirmed execution. Run with existing Django test settings: pytest -q tests/test_payment_recovery.py.
