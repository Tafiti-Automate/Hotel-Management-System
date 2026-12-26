# Isolated hotel inventory and purchasing history

This is stage one of hotel operational evaluation data. It is **synthetic**, not a migration of customer records or actual supplier evidence. Never run on real business books. It expects the existing combined evaluation tenant with an audited synthetic supermarket import, an active `Hotel` hospitality branch in UGX, and an empty hotel operational scope. Shared catalogue reference rows are added with reserved `HTL-H-` identifiers; existing supermarket records are not rewritten. Do not run on a production hotel installation. Take a database snapshot and pause application traffic and jobs before any rehearsal or import.

## Preview, rehearse, apply

In the backend shell, verify deployment and branch identity first:

```sh
python manage.py check_tenant_installation
python manage.py combined_branch_plan
python manage.py seed_hotel_history --help
```

Run `python manage.py seed_hotel_history --tenant-id TENANT_UUID --branch-id HOTEL_BRANCH_UUID --days 60` for a read-only preflight. It reports the exact projected quantity of articles/stores/suppliers and refuses existing hotel operational rows, reserved identities, incompatible stores, missing role groups or a missing synthetic retail marker. It does not require changing passwords or migrations.

On an isolated backup/restored evaluation database with all app traffic paused, add `--rehearse --confirm-synthetic --confirm-isolated` to exercise the full workflow and always roll back. Inspect the report. Only after a successful rehearsal, run the same command replacing `--rehearse` with `--apply`. Repeating the apply detects the audit completion marker, and does not create duplicate records. The write transaction holds a tenant provisioning advisory lock and locks the target branch, but does not substitute for pausing website traffic or scheduled workers.

The history creates distinct store-based consumable categories with base UOMs, three suppliers and price lists per category, receiving stock against a purchase order, accepted inspections, posted GRNs, matched **unpaid** supplier invoices, and departmental stock issues with historical costing. Simulated procurement approvals are reconstructed as historical records, not represented as real approvals from actual employees. Independent synthetic finance and management actors post balanced GL journals. Generated actor accounts have unusable passwords, no staff/superuser access, and are deactivated before commit. No existing user password, role or employee assignment is changed. No supplier correspondence, actual payment, fiscal invoice, or external side effect is intended. VAT is not modelled in this stage; do not use the generated figures for tax filings. The import rejects any quantity, batch, stock valuation, journal or invoice reconciliation failure and rolls back the complete stage. Audit timestamps record the actual import time; simulated transaction time is recorded separately as metadata.

Check after apply:

```sh
python manage.py audit_grn_posting --branch HOTEL_BRANCH_UUID --strict --json
python manage.py verify_audit_chain
```

This stage does not populate restaurant sales, bookings, payroll, assets, housekeeping or maintenance; those follow separate service-driven stages. Actual operational or fiscal history must be imported from authentic records into a controlled environment. The shared reference catalogue additions are visible as catalogue data, not as retail sales offers. Do not claim generated records are real transactions.
