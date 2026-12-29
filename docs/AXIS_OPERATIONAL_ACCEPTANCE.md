# AXIS operational acceptance (fictional transactions only)

## Scope and safety
This is a test suite for the combined hotel/supermarket product, not a live tenant migration or authorization to conduct financial or supplier transactions. Run it against the disposable settings. Never substitute deployment database credentials or enable live payment, supplier email or fiscal providers. All records, employee accounts, vendor quotes, receipts, and payment confirmations in these tests are fictional.

Baseline branch `back$front` at commit `024daec4208a8521b24eac0177eef86a3b05bd5d` passed the full backend (783 passed; 7 skipped), selected PostgreSQL (57 passed), frontend (244 passed plus typecheck/build), browser and shared gateway acceptance at 22:27 EAT on 24 December 2026.

## Rehearsals
* Procurement: original request 28 units; approve 28, fulfill 20 from Stores; buy only 8 after 3 supplier quotations. Create/approve/print/release LPO, receive 3 + 5 separately, sign the issues, match invoice UGX 20,000, independently authorize and release a synthetic payment instruction; releasing is NOT bank settlement.
* Hotel: contract reservation/check-in and folio, waiter/KOT/chef/cashier room-charge, actual ingredient depletion, independently approved and posted journals, reconciliation, accommodation charge, verified synthetic bank settlements, checkout and two independently closed audit dates. Room charging is gated by explicit per-folio authorization and configured accounts; no live funds.
* Retail: exact manufacturer barcode including leading zero, generated barcode alias, multipack/individual pricing, reserve and quarantine protection, native sale, controlled returns, approved resellable-stock recovery vs damaged stock, and reconciled till. Hardware scanner, printer and EFRIS workflows need separate site acceptance.
* Finance: verify the posted-only profit and loss and balance sheet from native sales/GL, with independent review and preserved opening-balance control. GRNI and inventory GL preview are controlled reporting, not automatic final journal posting.

## Run in isolated CI
The materials-control workflow runs these new regression files in the regular backend suite and explicitly selects them on disposable PostgreSQL. For a local disposable database, run from repository root with the test setting:

```sh
DJANGO_SETTINGS_MODULE=core.settings.test PYTHONPATH=hotel_erp_backend python -m pytest hotel_erp_backend/tests/test_operational_procurement_rehearsal.py hotel_erp_backend/tests/test_hotel_operational_journey.py hotel_erp_backend/tests/test_retail_barcode_acceptance.py hotel_erp_backend/tests/test_combined_finance_rehearsal.py -q
```

## Northflank deployment checklist (read-only before any change)
- Public frontend login and gateway `/api/v1/ready/` and `/api/v1/health/` returned healthy on 24 December 2026. These endpoints do not identify the deployed source commit.
- In the authenticated Northflank dashboard, compare both deployed service revisions to the intended tested candidate, not simply latest successful build. Confirm both services share the compatible release.
- Confirm dedicated database binding, backups and restoration rehearsal, TLS, current migrations and no outstanding migration plan. Rehearse restoration on a disposable database; no migration or restore on the live tenant in this test.
- Confirm conditional features and approved account mappings, branch/outlet/store assignments, retail fiscal/payment prerequisites, and staff training.
- Production readiness remains blocked until these checks and site-specific physical hardware/operational acceptance are documented. Do not imply a green CI run is a live deployment or a certified fiscal integration.

## Retail selling-unit availability follow-up

Catalogue availability for non-weighed offers is the number of complete
selling units supported by available base stock, rounded down. A six-pack
offer is unavailable when only three loose units are available; the separate
piece offer can still be sold in whole units. Weighted offers retain decimal
availability (up to four decimal places in both the catalogue and POS).
A weighed offer below one unit opens a blank measured quantity instead of
assuming a weight; the cashier must enter the actual measurement. Reserved, quarantined and ineligible batch stock remain
protected by the existing server checks.

POS product tiles, search results and exact barcode scans consistently reject
unavailable packs. Manual non-whole quantities cannot obtain a verified quote.
A repeated scan exceeding the currently reported whole-unit availability is
retained as an unresolved barcode until the cashier reconciles the physical
basket. The server still validates aggregate demand across all selling units,
live prices, lot eligibility and stock before recording a cash transaction.
No payment, posting, VAT, receipt, or inventory mutation policy changes.

The API tests include 17 available pieces (two six-packs), a completed
synthetic sale leaving three available pieces (zero six-packs), and a weighed
offer with 0.375 available. The existing authenticated retail till browser
rehearsal now exercises the current mobile grid/list catalogue, name lookup,
unavailable barcode, invalid whole-unit quantity, measured decimal quote,
repeated scan above stock and reconciliation before
continuing through the existing till-close and manager review.
No schema migration or physical device certification is implied.
