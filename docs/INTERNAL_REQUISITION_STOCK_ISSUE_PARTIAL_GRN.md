# Internal requisition search, valued dispatch, stock movements and partial GRNs

1. **Searchable source store and destination cost center**: Outlet Supervisor
   can search authorized branch issuing stores and their own assigned destination
   cost center. The backend checks the explicitly selected destination matches
   their employee assignment; selecting another department is never accepted.
2. **Issued valuation**: Storekeeper Transfer Dispatch reads the *committed*
   StockIssueItem.dispatched_unit_cost snapshots after dispatch and displays an
   internal valued transfer/issue voucher with per-Article unit cost, line value
   and total issued UGX. It does not calculate values from current WAC after
   dispatch. This cost readout is limited to Cost Control/Stores/Finance roles.
   Outlet pickup vouchers remain quantity-only per the role privacy boundary.
3. **Stock on Hand**: the table's movement column now reads
   "Issued / transferred" and reports cumulative *outgoing* ledger quantities
   from real store issues, physical-to-transit dispatches and store transfers.
   Pending reservations remain separately recorded and visible in the detail
   drawer; Available equals physical SOH minus reserved and quarantined stock (see recorded balance evidence).
4. **Partial receipts**: in the approved receiving workflow, the Receiving Clerk's
   saved and locked blind count/inspection posts only accepted quantities to SOH
   atomically. No second Stores posting is required. A partial 4-of-10 delivery
   increases stock by the accepted 4 only and leaves the other 6 outstanding.
   Existing legacy/manual unposted GRNs remain visible in the authorized Stores
   posting queue; posted GRNs are never posted a second time.

QA: test multiple stores with duplicate names across branch, destination
security rejection, quantity-only requester responses, valued Stores dispatch,
stock ledger outbound totals and partial GRN posting with open fiscal periods.
