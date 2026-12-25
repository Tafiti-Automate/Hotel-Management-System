# Tafiti AXIS — EFRIS implementation and UAT plan

Prepared 25 December 2026. Source baseline: `89f4940`. This planning branch does not implement or activate a fiscal adapter, submit taxpayer records, create live invoices, or enable a fiscal retail pilot. The current RP6/RP7 fiscal readiness block remains intact.

## Decision

Build a **single fiscal document service** for AXIS, with a per-taxpayer, per-branch/device configuration and a reviewed provider adapter. Reuse the same service for hotel, restaurant/bar POS, supermarket and any future invoicing system. Keep inventory movements, commercial bills, tender receipts, fiscal documents and general-ledger journals distinct, linked by immutable source references. Direct system-to-system access and provider accreditation are a URA process; alternatively select an accredited integrator and confirm its documented interface and contract. The actual URA-provided current interface specification and approval must precede transport code.

## Official checklist, assessed against source

URA publicly publishes a developer [UAT checklist](https://ura.go.ug/en/download/efris-system-to-system-integration-uat-readiness-checklist/) (July 2023, references business requirements v1.5). The current interface version must be obtained through URA rather than assuming this older checklist is the current wire contract. The checklist requests provider and taxpayer details; software used for multiple taxpayers also requires the associated taxpayer schedule and later URA agreement. This is a preliminary gap assessment, **not** a completed or signed UAT form.

| Readiness criterion (paraphrased) | Existing AXIS evidence | Required before marking ready |
|---|---|---|
| Catalogue of saleable goods and services | Retail Item/RetailOffer, Hotel menu/check and accommodation configuration | Approved URA goods/service code and unit mappings per applicable taxpayer; missing/unmapped codes stop fiscal issue. |
| Upload or adjust stock | StockLedger, inventory balances, goods receipt, transfers, stock counts, returns | Approved fiscal stock-in, adjustment and transfer semantics; prevent duplicates and reconcile to inventory. |
| Applicable tax categories and rates | RetailPrice holds standard, zero-rated and exempt categories plus rate; native bills record tax | Sync and validate against URA codes, including non-VAT taxpayers; no hardcoded blanket tax. |
| Fiscal invoice generation | Internal retail and hospitality receipts/journals only | Adapter, official identity verification and real acknowledgement; store fiscal identifier and verification information from URA only. Not ready. |
| Consumer/customer types | Customer directory, hospitality guest/corporate and retail sales | Explicit B2C/B2B/B2G selection, lawful identifiers, branch scoping, approved required-field validation. |
| Verify business/government buyer tax identifier | General Customer model lacks a dedicated validated TIN | Authorized identity lookup, verification timestamp/evidence and official exception rules; no guessed TIN or consumer personal identifier collection beyond required scope. |
| Stock update on invoice | Native stock movements are linked to actual sale/depletion | Ensure fiscal confirmation cannot post stock twice. Test source-to-invoice reconciliation including services and menu ingredients. |
| Credit note | Approved RetailCashReturn and POSItemReturn flows, supplier credit and journal controls | Link official note to original invoice, enforce approved reason/remaining quantity, independently reconcile amount and stock. |
| Credit-note cancellation | No official fiscal note cancellation adapter | Implement approved cancellation state transitions preserving original evidence; no destructive edits. |

Test environment prerequisites in the public checklist: device registration, thumbprint registration and test VAT status. All currently **unverified**. Do not fill or sign as complete.

## Internal AXIS mapping and controls

- **Retail:** `apps/sales/models.py` `RetailCashSale` has immutable receipt number, request key, gross/net/tax, line and movement snapshots, and links to journal/cashflow. Fiscal source should be that committed transaction (not a quote or retry of the cashier button), enriched only by approved product/buyer mapping. `RetailCashReturn` retains source receipt, item, quantity, tax, review/payout and GL evidence.
- **Hotel:** `apps/hospitality/models.py` `POSCashReceipt`, `POSElectronicReceipt`, `POSAccountCharge`, posted accommodation charges and payer billing windows supply the original billed transaction. `FolioSettlement` may merely collect a previously recorded receivable; a room charge and its later payment must not become two taxable sales. Tax point and document partitioning (folio, deposit, credit sale, complimentary, service charges) must be confirmed with URA and the client accountant before integration. `POSItemReturn` links a frozen cash-sale line.
- **Inventory:** `apps/inventory/models.py` `RetailOffer`, `RetailPrice`, `Item`, UOM/conversions and StockLedger provide item/quantity and tax snapshots. Align EFRIS product codes and stock semantics with canonical inventory; restaurant recipe ingredient depletion is not automatically a separate consumer invoice.
- **Organization:** `Hotel.tax_identification_number` is an existing internal field. It is not proof of EFRIS authorization. Configure verified taxpayer registration/profile, place of business and device separately; no credential in frontend, receipt logs or ordinary settings.
- **Finance:** Link fiscal document to source journal and reconciliation reports. Do not establish tax using provider rounding independently of the approved invoice; validate differences against the approved rules. Do not treat a failed submission as a fiscal receipt.

## Implementation order

1. Obtain current official UAT pack, interface requirements, signing/encryption/device provisioning rules, environment connectivity requirements, permitted offline handling, current product/UOM/tax data and approved test tenant. Resolve whether Tafiti Automate applies as a software integrator or uses accredited partner support. No live taxpayer credentials in chat, Git or source. 
2. Build per-taxpayer fiscal configuration and required mapping validations. Keep fiscal operations disabled by default; no tenant can inherit another taxpayer’s device or credentials. Role scoped Cost Controller configuration, Finance reconciliation, IT secure setup, cashier fiscal status only.
3. Store immutable source-based fiscal document records and a transactional outbox. Record stable source/document key, financial snapshots, document category, association to reversal and audit trail. Keep provider request/reference, attempts, evidence, response and state machine separate from commercial sales. A network timeout means unknown result, not permission to send a second taxable sale; use the provider’s approved status inquiry/recovery procedure before retry. No fiscal number/QR fabricated by a sandbox or internal service.
4. Implement authorized adapter against current transport/auth specification; isolate UAT from live credentials and host. Send only approved document types, respect published rate/timeout/recovery limits, secure sensitive tax data. Return acknowledgement only after verified outcome. No automatic retry for ambiguous status without reconciliation.
5. Add receipt presentation, fiscal status, reconciliation and exception handling. Pending/failed receipt is clearly not fiscalized. If URA authorizes offline mode/fallback, implement only the documented rules and deadlines; demonstrate recovery without duplicate issuance. Do not silently permit non-fiscal live sales in a required taxpayer environment.
6. Execute URA UAT against synthetic sample data: retail mixed standard/zero/exempt and returned goods, hotel cash/card and room bill with later settlement, B2C/B2B/B2G, corrected notes/cancellation, product/stock lifecycle, two tills/concurrent events, response timeout and duplicate prevention, independent taxpayer isolation, and verified official numbers/QR. Complete the current checklist and submit only with authorized consent after all evidence passes.
7. Proceed to accreditation/approved go-live and a supervised first client migration, with signed tax policy, opening inventory and reconciliation, rollback plan, secure credential rotation and staff training.

## Official starting points

- [URA system-to-system integration login](https://ura.go.ug/en/efris/system-integration/)
- [URA UAT readiness checklist and download](https://ura.go.ug/en/download/efris-system-to-system-integration-uat-readiness-checklist/)
- [URA EFRIS registration, approved channels and guidance](https://ura.go.ug/en/how-to-register-for-efris/)
- [URA EFRIS guidance: document types, stock, recovery and support](https://ura.go.ug/en/efris/)
- [URA accredited integrators](https://ura.go.ug/en/efris/list-of-accredited-efris-software-integrators/)

The official integration section requires authorized access. Request the current technical documents and UAT onboarding/provisioning information before implementing the transport. The public 2023 checklist does not specify endpoints, signature algorithms, exact request/response schema or production permission; these are deliberate blockers rather than fictional defaults.
