# Procurement Intelligence Centre (advisory, read only)

For the active branch-assigned **Cost Controller** and **Procurement Manager** in hotel and supermarket. Access follows the authenticated operating property and core module. Technical administrators and other roles cannot open the route or endpoints. The centre uses the existing approved procurement, goods inspection and receiving evidence. It never creates or approves requisitions, purchases, notifications, stock movements, payments or fiscal transactions.

| Section | Meaning |
| --- | --- |
| Supplier performance | Issued LPO cohort, actual physical arrival by a recorded due date, posted acceptance and rejection values; dates with no evidence are not counted as on-time. |
| Price variance | Prior issued LPO price changes use recorded approved quantities/base quantity and cost, same property/supplier/article/currency. Current scoped quote, allocated base-unit price or unsent LPO is compared to a strictly earlier comparable issued LPO. Non-base quotation conversions without a frozen factor, expiry/validity, unknown cost or no prior evidence remain unknown. Threshold defaults to 10%, adjustable 0–100%; review only, no automatic decision or accusation. |
| Current bottlenecks | Open approval, sourcing and delivery tasks as of today; waiting age from actual recorded timestamps. Only true due dates or recorded supplier lead time can be shown as past due. No invented approval SLA or duplicated already covered sourcing. |
| Purchasing commitments | Issued ex-VAT approved line prices × quantities, rounded by line and grouped by source department, supplier, release month and currency. Not accounting expense, invoice or cash paid. Unknown/mixed branch or missing evidence is excluded and counted explicitly. |

Report filters default to last 30 inclusive days, allow up to 366 days ending on or before today. Current backlog is independent of the selected period. Supplier performance is the issued cohort with receipts cut off at report end; not a retrospective reconstruction of historical status. Currency denominations are never added together.

## Acceptance

- Two real disposable historical issued LPOs (8 × UGX 1,000 and 8 × UGX 2,000), current allocated quotation UGX 2,500: commitments UGX 24,000; issued price change 100%; current allocation increase 25%, review at 10% but not 30%.
- Genuine browser login as hotel Cost Controller, actual sidebar route, all four sections, adjustment of advisory threshold, switch to allied supermarket login and verify no hotel supplier, commitments or backlog shown. No purchasing mutations, screenshots on desktop/mobile.
- Separate genuine Django/DRF role, scope, currency, missing evidence, historic price and bottleneck tests. Run full regression and selected PostgreSQL gates. No new migrations for this feature; the older consolidated PR9 audit includes sales.0008. Production deployment/configuration, physical hardware and EFRIS remain separate acceptance steps.
