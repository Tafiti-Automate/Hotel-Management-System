# POS settlement release gate

The existing hospitality check is a draft order, not a receipt. The preflight endpoint validates only; it does not authorize a cashier to collect money. All eight settlement types remain disabled for final posting.

## Cash and electronic first
- Cashier must own an active till at the assigned property and outlet.
- A server fingerprint protects against stale or replaced order lines.
- Cash tender must cover the total. Electronic tender must match it exactly and have a reference; a reference is not evidence of successful payment.
- Published recipe expansion and available stock/WAC are checked. No depletion is performed.
- Exactly one open fiscal period and a prior verified opening journal are required.
- No cost figures or stock quantities are exposed to cashiers by preflight.

## Before final posting is enabled
- Approve explicit property/outlet-specific revenue, tax liability, cash, clearing, inventory and COGS account mapping. Confirm whether menu prices include tax and configure item-level tax treatment. Do not assume a tax rate.
- Agree which operational transactions can be automatically posted, preserving existing independent approval for manual journals. Implement an atomic, idempotent settlement service and immutable receipt/payment evidence.
- Use the existing recursive recipe demand and inventory valuation rules. Prevent duplicate native-POS and imported-POS depletion. Confirm batch/expiry policy.
- Verify electronic payments with a provider or an approved reconciliation procedure; never infer receipt from a typed reference.
- Reconcile cashier shifts, including cash drops, refunds and approved variances. Distinguish provisional bills from final receipts and fiscal invoices.
- Add property isolation, concurrent PostgreSQL settlement/retry, rollback, fiscal-period, tax and stock tests. Run full backend and frontend regression suites and client UAT.
- Implement remaining six settlement types, bill split/merge/transfer, checkout, events and profitability reporting before final client parity.

Development is staged in the existing draft PR targeting back$front. No production merge until validation.


## Cash posting pilot (backend only)
A single atomic transaction now records a native cash receipt, operational cashflow,
ingredient movements, a balanced **draft** journal, and check settlement.
Retries with the same check, cashier, fingerprint and tender return the same receipt.
Manual journals cannot use the reserved native-pos-cash source prefix.
Native/external POS stock posting is mutually exclusive for the outlet/date.
Fiscal period closing is blocked while native receipt journals remain unposted.

Default configuration is OFF. The cashier UI intentionally does not expose a live
settlement button yet. Do not enable production until printer, shift reconciliation,
reversal, tax/fiscal-invoice policy, reports and PostgreSQL concurrency tests pass.
The pilot refuses tracked or batched ingredients and requires same-day till sessions.
Finance must approve actual account codes, payment method and tax rate for every recipe.

Example shape (placeholders, no real rates or accounts supplied):
```json
{"OUTLET_UUID":{"enabled":false,"native_only":true,"tax_inclusive":true,
"cash_payment_method":"APPROVED_CASH_METHOD","recipe_tax_rates":{"RECIPE_UUID":"APPROVED_RATE"},
"accounts":{"cash":"CASH_CODE","revenue":"REVENUE_CODE","tax":"TAX_CODE","inventory":"INVENTORY_CODE","cogs":"COGS_CODE"}}}
```
The environment variable is POS_CASH_SETTLEMENT_CONFIG. Leave it unset in production.

## Cashier pilot UI
The configured outlet can validate the same posting controls without writes, then explicitly confirm cash received. Receipt retrieval and internal receipt printing are connected. Native till summary records opening float + net cash receipts and compares the physical close count; discrepancies require a reason. Cash drops, refunds, supervisor variance approval, fiscal invoices and full reconciliation remain release gates. No production config is enabled.

## Electronic evidence pilot
Explicit outlet opt-in via POS_ELECTRONIC_EVIDENCE_OUTLETS (comma-separated outlet UUIDs, empty by default). Cashier submits exact bill amount and channel/reference; references are normalized and unique per channel across the system. Finance independently matches or rejects with statement evidence. Pending or matched evidence holds the bill against edits and cash settlement. Matching is NOT provider verification, payment settlement, or a receipt. Rejected references remain reserved. Do not enable this pilot in production before electronic posting, reversal and exception-resolution workflows are delivered.

## Credit / room charge pilot
The shared atomic native settlement service can debit an explicitly mapped noncash asset account, credit revenue/tax, deduct ingredients and create a draft journal without creating CashFlow. One immutable property-scoped POSAccountCharge per check. Credit customers require active property membership and a configured cumulative limit; room charges require the same property's open folio and checked-in reservation, plus configured folio limit. Native charges do not modify global Customer.balance or claim a full folio balance. Payment allocations, accommodation charges, checkout and reversals remain release gates. Configuration is disabled by default: inside the existing explicitly opted-in outlet config, add credit_sale or room_charge with enabled:true, receivable_account and limits (customer UUID or folio UUID to approved monetary limit). No real limits supplied.

## Special settlement authorizations
Finance prepares, General Manager independently approves, then cashier selects a property/outlet/date-bound authorization. Event charges create receivables (not a full banquet booking system). Meal plans require a unique posted cash-funded liability journal and remaining liability after draft commitments; zero-tax redemption policy must be explicitly approved. House use and complimentary consume ingredients at cost, with zero revenue and mandatory reasons; only explicitly approved zero-output-tax scenarios are accepted. Limits for special methods track cumulative menu value. No production tax policy or accounts assumed. Each method is separately disabled unless its outlet config contains enabled:true, plus cost_only_zero_output_tax_approved:true for house_use/complimentary or zero_tax_redemption_approved:true for meal_plan. The finance register records authorization and approval; venue scheduling, deposits, refunds, payment allocations, detailed event profitability and fiscal compliance are still pending.

## Draft bill operations
Bar Supervisor only; same-property/outlet, reason, server bill fingerprint, request UUID and permanent audit record. Split moves entire undispatched lines to a separate child check; merge moves undispatched source lines to an eligible target, preserving original lines as voided and cloning snapshots exactly. The source of a merge is marked void with explicit operation evidence. Table transfer rejects occupied or reserved tables and dispatched lines. Waiter transfer changes assigned responsibility, not original creator or role permissions. Cancellation is draft-only and rejects dispatched items and linked reservations. Pending/matched electronic evidence and financially settled checks are protected. No money, stock, or GL posting occurs in these operations. Partial-quantity split, KOT-aware moves, discounts and extra charges remain separate release gates.

## Partial quantities and discounts
Split can allocate a positive partial quantity of an undispatched line. Original evidence is voided; replacement and remainder retain original recipe, unit price and operator. Round the moved amount and discount once and allocate the exact remainder, conserving bill amount, discount and ingredient quantity. Supervisor line discount is additive, capped cumulatively by outlet policy and audited; original menu price remains intact. Add discounts:{enabled:true,max_percent:"APPROVED_LIMIT",tax_on_discounted_price_approved:true} to the existing outlet pilot config only after Finance approval. Discounts must leave positive line amounts; no discount for internal consumption or meal-plan redemptions. No tax rate or discount cap assumed. Additional charges and kitchen-dispatched cancellations remain pending; no generic fee or stock bypass introduced.

## KOT cancellation (reference Delete Item(s))
Supervisor request and independent chef decision before preparation. Pending requests hold the bill and prevent starting the ticket. Approved cancellation retains original KOT snapshots and voids the line, with fully cancelled tickets marked Cancelled. Prepared/ready items require a separate wastage/reversal workflow. No financial or wastage posting. Two-person approval is Tafiti's design choice.

## Extra Charge (client Options / tutorial 15)
One approved fixed service fee per open bill, selectable by Bar Supervisor with audited reason. Separate tax-inclusive fee snapshot and approved revenue account; no fake recipe or inventory deduction. Fingerprint, bill preview, printable bill, electronic evidence, receivables, cash receipt and draft GL include the amount. Internal consumption and meal-plan redemptions reject fees. Split/merge/cancellation require explicit audited fee removal first; policy changes require removal/reapplication. Off by default. Inside approved outlet config: extra_charges:{enabled:true,tax_and_revenue_approved:true,types:{APPROVED_CODE:{label:"APPROVED_LABEL",amount:"APPROVED_AMOUNT",tax_rate:"APPROVED_RATE",revenue_account:"APPROVED_CODE"}}}. No actual fee/rate/account assumed. Refund/reversal and multiple-charge policy remain outstanding.

## Room Service (client Options / tutorial 14)
Dedicated room-linked POS check opened by an assigned operator for an occupied room, registered guest and open folio; one open order per reservation/outlet, idempotent creation. Use existing menu/KOT; chef marks all active items ready before operator delivery confirmation. Delivery locks further additions and dispatch; cashier may charge only the matching approved guest folio, after delivery. No cash/electronic route for room service, no automatic payment or new folio posting at delivery. Room moves blocked while a room-linked check is open. Undispatched/fully voided room orders can be cancelled by supervisor with audit; prepared orders need reversal workflow. No production financial configuration activated. The source photo establishes Room Service action, not exact vendor workflow; delivery acknowledgement and occupancy controls are Tafiti design choices.

## Returns / Reversed Sale (full cash refund pilot)
Original posted native cash receipt remains immutable. Same-day original open till and cashier only. Cashier requests full refund; independent GM approves or rejects with evidence. Cashier confirms actual physical payout; one linked cash outflow and balanced draft journal reverse the original cash, revenue and tax accounts including service fees. No COGS reversal or inventory recovery; prepared food remains expensed. Original receipt displays refunded status. Till cash reconciliation subtracts recorded refunds; unresolved requests block till closing and fiscal closure; refund journals must be posted. Enable only with approved outlet refunds:{enabled:true,full_cash_no_stock_recovery_approved:true,tax_reversal_approved:true}. No funds automatically transferred. Partial refunds, cross-day refunds, new-till refunds, noncash reversals, physical stock recovery, fiscal credit notes and formal waste reporting remain release gates. Rejected requests are terminal for this pilot. No production tax policy inferred from photographs.

## Deposits (client Deposits / POS Reservation Deposit)
Controlled cash advances for restaurant bookings at the assigned outlet, and accommodation reservations at an explicitly designated property outlet. Cashier records confirmed cash, idempotent receipt, draft cash-debit/liability-credit journal and till reconciliation. Finance may allocate a posted deposit to a matching posted room-charge receivable or restaurant credit-sale receivable linked to the same member/reservation. Allocations reserve both deposit and receivable balances, prepare a noncash liability-debit/receivable-credit journal and need independent approval; no new revenue or cash. Pending allocations count against available credit. Restaurant cash/electronic settlement is blocked while an unapplied deposit exists. No deposit refunds, forfeiture, partial cash-plus-deposit settlement, accommodation-rate billing, or tax invoices yet; bookings with unapplied advances cannot be cancelled until a resolution workflow exists. Disable by default; configuration under approved outlet: deposits:{enabled:true,advance_liability_tax_policy_approved:true,accommodation_enabled:false,liability_account:"APPROVED_CODE",max_per_booking:"APPROVED_AMOUNT"}. No actual limit or tax policy inferred. Client confirmation required before activation.

## Close Day (client Options / Close Day)
Native outlet current local business date only. General Manager signs off a fingerprint of daily reconciliation including cash sales/refunds/deposits, noncash methods, tax, ingredient costs, physical till counts and variances. Open checks/tills, unfinished KOTs, pending cancellations/electronic evidence/refunds, unposted native journal references, external POS imports and invalid fiscal periods block closure. Immutable snapshot, no reopening; new native orders, tills, settlements, deposit collection/allocation, refunds and imported stock depletion blocked for closed outlet/date. Enable via approved outlet day_close:{enabled:true} inside existing native config. No backdated closure, arbitrary posting date, full property night audit, room rates, or electronic settlement. Management sign-off is a Tafiti control, not verified vendor behavior.

## Number of Pax / Footer Notes / Preset KOT Notes / Posting Date
Optional per-check pax, 1–255; booking party size used when omitted. Existing records remain unknown. Supervisor changes open check pax with fingerprint and audit reason; split child count remains unknown and merge destination count is unchanged pending explicit guest-count correction. Not a unique cover-count metric. Outlet documents configuration inside existing native pilot: documents:{footer_note:"APPROVED_TEXT",kot_notes:["APPROVED_NOTE"]}. Footer snapshotted at check opening (including room service), copied to split child and displayed on bill/cash receipt/account charge payload. No retroactive footer changes. Presets are optional operator shortcuts and free-text KOT notes remain available. Posting Date is server-controlled Kampala date for provisional settlement; actual receipt uses its recorded business date. No arbitrary backdating or historical day reopening. Values/text require client confirmation; no actual footer or notes assumed.

## Printer profiles (reference POS Printers)
Outlet documents.printers accepts kot, bill and receipt profiles with label and paper (58mm, 80mm or A4); default is A4/system print dialog. Browser layouts use conservative printable widths. KOT copies preserve loaded ticket details, cancellation warnings and COPY label, do not dispatch or change orders. Cash receipts and bills use selected outlet profile. No automatic physical routing, printer discovery, silent printing, verified spool success or print audit history. Actual printer driver/paper configuration and hardware UAT remain required.

## Consolidated Selling Interface
Responsive menu cards beside Current Order; assigned outlet and check selectors in header. KOT dispatch, BILL review/print, TABS table and check register, role-gated SETTLE, OPTIONS navigate existing protected workflows. No fabricated menu categories or unavailable vendor behavior. New check selects returned check. Loading guards separate current selection from previously loaded menu and order data. No backend settlement policies changed. Browser/UAT visual comparison and remaining functional parity required.

## Client Profitability Statement — first reporting slice
Source: Profit or Loss Format.xls, visible Format sheet, rows 8–57. MTD and YTD Actual, Budget, LY Actual and percentage pairs appear in the original order with central label. Posted internal GL only; explicit property approval and code-to-row mapping required, no implicit name classification. Unknown, unmapped or missing-history columns are unavailable; net profit must reconcile exactly to GL. Budget procurement caps are not financial budgets; no historical or budget amounts copied from the workbook. YTD calendar year and percentages of gross operating revenue are provisional conventions requiring client approval. Detailed department schedules rows 59 onward, approved budget ingestion, occupancy/ARR/FX/RevPAR and exact formula parity remain outstanding. See docs/CLIENT_PROFITABILITY_MAPPING.md.

## Phase 5.2 departmental reports and budgets
Rooms and F&B source schedules with explicit detail mapping; department totals reconcile to summary. Monthly account budgets prepared by Finance and independently approved by General Manager. Missing/mismatched months or partial-month comparison remain unavailable. No journal or procurement posting from budgets. Other departmental schedules and exact workbook/formula parity remain outstanding.

## Phase 5.3 expanded workbook schedules
Visible Format row labels through 806 included, additional direct mapped operating departments and overhead detail totals. Internal Laundry and Staff Cafeteria charge-outs intentionally remain unavailable; overlapping Boat/Jetty/Transportation/F&B rollups and exact formula parity require approval. No fabricated transfers or postings. Occupancy, ARR, exchange rate and RevPAR still pending.

## Phase 5.4 room performance
Daily approved statistics and explicit lodging-only posted GL reconciliation provide workbook rows 8–12. Current date and incomplete periods unavailable, no assumed historical inventory or currency rates. KPI formulas are proposed definitions subject to client approval, not certified workbook formula parity. Budget KPIs and automated night audit remain outstanding.

## Phase 5.5 Excel report export
Authenticated property-scoped XLSX from the verified report service, source row positions and 13 columns, notes and print setup. Values are server-calculated snapshots; exact legacy layout/formula parity and outstanding operational allocation policies remain release gates.

## Detailed P.O.S Sales (reference photos 11.07.15 and 11.07.37)
Combined property-scoped sales evidence; order, bill (existing check reference), cash receipt views; order/settlement date, outlet, cashier, customer, table, status and reference filters. Receipt view uses recorded cash receipts only. Native settlements, internal consumption and draft order values explicitly separated; no card/phone postings assumed. Refund shown against its original receipt with separate date and journal status. View Order Details lists active/voided lines and KOT; internal receipt copy only. Cashiers Report shows whole till sessions by opening date, not cash movement for arbitrary periods. Results >500 require narrowing rather than truncation; UI pages 50 and CSV includes all loaded results. No new posting, no migrations, no automatic deployment. Client presentation and electronic/external sales parity pending.

## Phase 6.2 Points of Sale Management
Original photos 11.08.45 and 11.09.16 show menu items, category, price, currency, description, hide and management controls. Dedicated Cost Controller catalogue uses the canonical Recipe record, not a duplicate inventory catalogue. Profile metadata and change history are property scoped; hidden items excluded from sale and rejected server-side on addition. New prices apply to future order snapshots only. Updated POS sends expected price to reject stale display quotes; older API clients may omit it. Cost preview requires positive outlet WAC for every leaf, explicit review, not tax-inclusive price calculation or bulk repricing. Price writes require change_recipe permission and reason; separate manager approval is not implemented. New menu recipes and publication remain in Recipe Costing. No foreign currency, separate category CRUD, destructive deletion or client data seeded. Migration required before frontend release.
