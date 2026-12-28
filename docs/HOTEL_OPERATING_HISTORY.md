# Hotel staff access and isolated operational history

This is generated, realistic operating data for an isolated combined evaluation tenant, not
actual guest, supplier, employee, bank or tax records. Do not use it in production books or
submit the generated records to external fiscal, banking or payment systems.

Before importing, back up the database and suspend business activity for the target Hotel
branch. Confirm that the deployed release contains the commands and that migrations and
tenant binding checks succeed.

1. Run `seed_hotel_history --tenant-id TENANT_UUID --branch-id HOTEL_UUID --days 60`
   for a read-only plan. Add `--rehearse --confirm-synthetic --confirm-isolated` to
   execute and reconcile a transaction that is rolled back. If it succeeds, use
   `--apply --confirm-synthetic --confirm-isolated` instead to persist the records.
   This stage creates inventory, procurement, stock issues, matched unpaid supplier
   invoices and related posted ledger records; it does not transmit payments.
2. Run `provision_hotel_staff --tenant-id TENANT_UUID --branch-id HOTEL_UUID` for a
   preview. Add `--apply --confirm-isolated` to create branch-scoped staff logins.
   Unique temporary passwords are displayed once after commit and expire after 24
   hours. Store them privately, change them on first login. Existing unrelated
   accounts and workspace links are preserved. For explicit rotation of a managed
   account, add `--role ROLE_KEY --rotate`; see command help for valid keys.
3. Run `seed_hotel_front_office --tenant-id TENANT_UUID --branch-id HOTEL_UUID`
   for the accommodation and housekeeping plan. The inventory history determines
   the historical date range. Use `--rehearse --confirm-synthetic --confirm-isolated`
   before `--apply --confirm-synthetic --confirm-isolated`. This creates room
   types, rooms, reservations, guest folios, nightly charges, simulated settlements,
   checkouts and inspected housekeeping tasks. It does not close night audits or
   make external payments. Modelled tax is for evaluation only.
4. Inspect the hotel dashboards, permissions, journals and stock reports, and run
   `audit_grn_posting --branch HOTEL_UUID --json`.

Every write requires explicit isolation confirmation, and the import stages refuse
conflicting existing Hotel operations. Do not bypass these checks or clear existing
business data to force a seed. Report blockers and reconcile/import genuine business
records through approved workflows instead. Food and beverage transactions, HR/payroll,
maintenance and asset histories need their own reconciled stages.


## Current role-owned work queues

After the historical import and staff provisioning, preview:
`python manage.py seed_hotel_work_queues --tenant-id TENANT_UUID --branch-id HOTEL_UUID`.

On an isolated backed-up evaluation database, run the same command with
`--rehearse --confirm-isolated --confirm-synthetic` before replacing
`--rehearse` with `--apply`. The command creates new department requests,
store purchase requests, price proposals, draft and pending LPOs, independently
approved LPOs, two ready deliveries, and two new reconciled GRNs recorded by the
managed Receiving Clerk. Accounts Payable receives a draft and matched invoice;
no supplier payment or external email is transmitted. Existing historical GRN
attribution and all supermarket records remain unchanged.

Completed historical deliveries will not appear in the receiving inbox. A
Receiving Clerk can see their own GRN history, not history attributed to other
employees. The new current queues supplement, rather than replace, the completed
60-day records. Accommodation, housekeeping, F&B, HR/payroll and maintenance
remain separate stages. Only run these commands in the isolated evaluation tenant.
