# AXIS Phase 1: create / edit / save contract audit

Baseline: `89f4940910a2ec88bc1275463f949d67296c1c25`.
Scope: role-scoped routine master records, employee registration and hotel room master. All scenarios are fictional; no production database, payments, notifications or credentials used.

## New run-ready regressions

`hotel_erp_backend/tests/test_axis_master_form_audit.py` exercises HTTP JSON / multipart writes under actual token-authenticated employee roles and a combined hotel + supermarket profile. Payloads were traced from `FormDrawer.tsx` / `lib/api.ts:toBackendPayload` and direct screen submit handlers. These are real backend API submissions, not DOM clicks or a claim of physical end-to-end acceptance. Integration CI must report pass/fail on the final candidate.

| Form / control | Actual UI path | Role & sector | Form submission, validation and persistence evidence |
|---|---|---|---|
| Major / Item Group | ArticleManagement / FormDrawer | Cost Controller, both | Register hierarchy, edit child, deny Cashier group write |
| Unit | UnitManagement / FormDrawer | Cost Controller, both | Register base and carton units, edit carton, preserve inactive state, deny Cashier |
| Article | ArticleManagement / FormDrawer | Cost Controller, both | Actual VAT/classification/base-UOM flags, edit name/reorder, preserve inactive state |
| Unit conversion | UnitManagement / FormDrawer | Cost Controller, both | Carton conversion 12 → 24, reload exact factor |
| Supplier | SupplierManagement / FormDrawer | Cost Controller, both | Phone, address, email, optional registration, payment terms edit; deny Cashier |
| Supplier quotation | SupplierQuotationOptionOne / FormDrawer | Cost Controller, both | Actual payload create/edit, duplicate guard, invalid unit/date friendly HTTP 400, original price and audit actor preserved |
| CSV quotation import | SupplierItemPriceViewSet.import_catalogue | Cost Controller, both | Real file upload, historical source imported vs manual, unchanged import creates no duplicate/relabels no history |
| Store | OperationsAdmin / FormDrawer | Cost Controller, both | Own branch create and edit address; reject other branch; deny Cashier |
| Department | FormDrawer | Cost Controller, both | Create and edit description |
| Employee registration | EmployeeDirectory / FormDrawer | HR Manager, both | Authorized options, exact wizard payload, registered employee only, idempotent key, personal edit, reject other branch |
| Room type / room | RoomManagementWorkspace | Front Office Manager, hotel | Create and edit through actual form contract, reject other property |
| Hotel room form in retail workspace | RoomManagementWorkspace endpoint guard | Cost Controller, supermarket | Module rejects write HTTP 404 |

The tenant catalogue (categories, units, articles, conversions, suppliers, quotations, departments) is shared by design; models do not contain a mandatory per-branch foreign key. Rooms, employees and stores preserve property ownership; the tests don't invent isolation for shared master records.

## Confirmed code defect and correction

1. Supplier quote validation wrote new fields onto the serializer's persisted instance before `update()` examined old values. That prevented a revision from producing the prior-price history required by the on-screen comparison. Validate a copy, row-lock the current quotation, snapshot its old commercial terms and actor, save atomically.
2. CSV imports previously invoked `.first()` twice when trying to set historical source, and would attempt to relabel even a pre-existing snapshot after an unchanged import. Pass a server-controlled source to the creation of the history record instead.
3. The quotation model's field ValidationError was passed straight out of serializer validation, unlike other guarded serializers. Map it to DRF field-level HTTP 400, so invalid units or expiry dates are actionable rather than an HTTP 500.

4. The UOM and Article editors expose no status control, but their payloads previously always sent is_active=true. Saving an inactive record silently reactivated it. The form payloads now omit the field; POST uses backend defaults and PATCH preserves status. Mapping tests plus API persistence assertions cover this.

No new migrations, production deployment, external supplier messages, or financial postings.

## Coverage ledger, not blanket acceptance

Baseline has dedicated suites for department and store master creation, employee wizard and lifecycle, room master configuration, role switching, retail catalogue and barcode, requisition creation and approval, and the previous end-to-end procurement / hotel / retail / finance rehearsal. They must be rerun on the integrated candidate; this audit does not re-label old or mocked tests as new real-browser verification.

The following UI write surfaces have source contracts or existing targeted tests, not new Phase 1 browser execution. Remaining execution should use isolated fictional tenants and actual role sign-in, observing network payload, response, visible reload, wrong role, duplicate and date/quantity validation:

- Organization / IT: HotelProfile (company create/edit/logo), AccessManagement (user/role creation/update), EmployeeAccessRequests (request/approve/provision), SecurityCentre (account actions); access boundary audit covers these separately.
- HR: HRAttendanceWorkspace (attendance/shift creation, approve), HRLeaveWorkspace (create/review), employee document upload, HRPayrollWorkspace/HRPayrollRegister (finance audit); upload verification, keyboard/focus and failed-network recovery pending.
- Front Office: FrontOfficeWorkspace (guest/reservation, check-in, check-out), FrontOfficeExtension (corporate/rates/groups/cancellation, billing windows), HousekeepingCentre, MembershipDelivery, HotelNightAudit, POSMenuManagement and SupportingDepartment forms; earlier operational tests cover selected workflows, not every form.
- Procurement: DepartmentRequisitions (draft + line create/edit), StorePurchaseRequests, MarketLists, ProcurementWorkbench (LPO quantity, supplier allocation, quotations, approvals, GRN and inspection), ReceivingClerkWorkspaceV2, FinancialManagerLpoWorkspace. The operational procurement rehearsal covers the primary successful chain; draft edit, cancel and wrong-parent policy require broader stock/access audit. A source review identified StoreRequisitionItemViewSet checks old requisition on edit, not new supplied requisition; routed separately to inventory/access audit.
- Inventory: InventoryWorkbench, MonthEndStocktake, DepartmentSupplyWorkspace, OperationsAdmin, MaterialsControl, OutletWorkflow, RetailCatalogue, RetailBarcodeCentre (offer/price/barcode/photo/labels), RetailImportPanel, RetailReturns, InventoryBatchRegister and stock-related forms. Stock integrity and retail journeys audited separately.
- Accounting: FinanceWorkbench, BankStatementCentre, ChartCentre, AccountMapping, EventFinanceCentre, ElectronicClearing, AccommodationBilling, PeriodCloseCentre and PayrollAccrualCentre. Independent totals audit covers these separately.
- Resilience / mobile: RetailCheckout, RetailDevices, PublicRetailDemo, HospitalityWorkspaces POS, all browser save/retry/refresh states. Network and device audit separately.

This matrix deliberately distinguishes tested HTTP form contracts, earlier selected journey tests and unexecuted browser interactions. Before full client acceptance, finish the missing role-by-role browser execution; include physical printer/scanner and offline synchronization in a disposable or approved staging system.
