# AXIS Cost Control Intelligence

Five additional live, read-only reports appear in **Report Center → Cost Control Intelligence**. Cost Control, Finance and General Management access their own property; purchasing roles access the two supplier reports. Technical administrators retain permitted tenant-wide report access. No data is read from another tenant.

| Report | Evidence |
| --- | --- |
| Actual vs Theoretical Consumption | Approved/applied physical count anchors and immutable stock ledger movements between posting timestamps. The closing count date selects the report window, with earlier opening counts retained. Theoretical usage uses frozen POS depletion, not current recipe versions. Actual estimate = opening physical stock + other net recorded movement − closing physical stock; waste and unexplained residual shown separately. Missing or unreconciled evidence suppresses actual estimates. |
| Stock Loss & Waste Exceptions | Applied count shortages/surpluses and physically posted waste with source references and original valuation evidence. Corrections are visible; no inference of misconduct. |
| Menu Cost & Profitability | Posted native/imported POS evidence, food cost %, margin, sold and returned quantities, frozen COGS and current recipe target when known. Missing tax/cost evidence stays unknown. Paid cash refund revenue reduces period revenue without restoring consumed COGS. No mixed-currency total. |
| Supplier Delivery Performance | Issued LPO cohort by property/supplier/currency; on-time delivery, partial receipt, acceptance, rejection, unposted and outstanding quantities valued at approved ex-VAT cost. Undated orders excluded from on-time percentage. |
| Supplier Ordered Price Trends | Comparable issued LPO unit costs normalized to frozen purchase/base-unit quantities, including a prior LPO outside the report window where needed. Never compares different currencies or properties. |

All reports default to the last 30 days, up to 366 selected days, not beyond today. Evidence, limitations and scope appear in the report; values with missing evidence are not zero-filled. Report Center already provides search, refresh, PDF/Excel/CSV export and detail drawers. Financially meaningful totals must never add unlike quantities or currencies. Historical imported POS data may lack currency/tax/recipe identity; reports tell the truth rather than reconstruct them.

## Exception notifications (optional, no automatic transactions)

Set `INVENTORY_LOSS_ALERTS_ENABLED=1` **only on a prepared dedicated tenant** after staging verification. Cost Controllers receive in-app alerts for posted shortage counts and submitted or flagged waste; Finance/GM receive count loss and flagged waste, within their own property. Alerts deduplicate by staff/source/transition; checks look back seven days from posting or review. Use the existing inbox polling or schedule the tenant-local command `python manage.py sync_cost_loss_notifications` hourly. This is separate from the advisory replenishment flag and command.

No automatic requisitions, purchase orders, waste posting, stock adjustments, supplier messages or accounting transactions are generated here. The original approval and posting workflows remain authoritative. A shortage starts an investigation, not an accusation. Review counts, legitimate spoilage, transfers, receipts, returns and actual physical stock before proposing any action. The feature is designed for both hotel and supermarket operation; recipe metrics naturally require POS recipe evidence.

## Acceptance

- Count-reconciled synthetic fixture: opening 100 kg, 20 kg POS recipe depletion, 5 kg posted waste, 10 kg receipt, closing physical 82 kg. Actual estimate 28 kg; unexplained 3 kg, 15% of theoretical; historical count loss valued at original posting cost even after WAC changes.
- No opening balance or unmatched book movement must suppress actual usage rather than inventing it.
- Supplier price snapshots across purchase-pack conversion and partial/late GRNs, different currencies and other property exclusions.
- Native/imported F&B sales, frozen cost, missing historical cost, remapping and paid refunds, no cross-property leakage.
- Verify role-based API access and existing Report Center navigation, exports and notification deduplication. No production tenant/configuration changed by this release.
