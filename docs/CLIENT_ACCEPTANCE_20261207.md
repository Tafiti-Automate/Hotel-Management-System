# Client acceptance fixes — 7 December 2026
- Supplier registration optional: normalize absent values to NULL, preserve uniqueness for real registration numbers. Migration required.
- Hide Fixed order QTY on standard vendor quote screen; existing catalogue minima retained.
- GRN header distinguishes invoice, delivery note (invoice fallback only), actual receiving store/direct department and requesting department.
- Stock balance shows physical stock, free quantity and actual approved reservations with discrepancy warning. No automatic stock mutation.
- Physical count trailing zeros removed without rounding or treating null as zero.
- Variance register loads submitted/approved/applied counts independently of the ledger, lists author and counter, retrieves selected count lines, and pages selected item/store movements. No broad ledger download. Very large count registers/count sheets remain subject to the existing 20-page safety cap and need dedicated paging if encountered.
- Procurement bulk review now saves all decisions and opens LPO preparation in one action after success; it never submits or approves the LPO automatically. Validate the transition with real user scenarios.
- Live reservation reconciliation and GRN print layout verification remain required.
