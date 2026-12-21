# Tafiti AXIS — combined hotel and supermarket

Combined is an explicitly separate installation profile, for a business that operates both a hotel and retail branches under one company. It does not change the existing hospitality or retail-only installations. Independent companies still require distinct tenant databases and hostnames. There are no subscription plans or billing entitlements in this configuration.

## Safe initial setup

1. Register a new **Hotel + supermarket** business in the private tenant registry, select the full combined module preset, and provision its dedicated PostgreSQL database, host and worker. Run the normal tenant binding and migration steps. Never change an existing installation's profile or database binding in place.
2. Set `AXIS_DEPLOYMENT_PROFILE=combined`, `AXIS_RETAIL_ISOLATED_INSTALLATION=1`, and the canonical `AXIS_TENANT_ID` and `AXIS_TENANT_HOST`. Use the same profile on the private gateway route. The single-business cloud adapter supports an explicit combined profile as well. Use the same existing verified TLS and dedicated role/database requirements.
3. Sign in with the setup administrator and create the hotel branch and supermarket branch using the shared branch/organization forms. Create their stores, staff profiles, and role assignments. Each operating account must belong to an active employee in one active branch. A retail cashier also needs the normal active retail outlet assignment. Keep stock organized in distinct stores.
4. Run `python manage.py combined_branch_plan` against the bound worker to list the branch UUIDs. Set `AXIS_COMBINED_BRANCH_SECTORS` to a JSON object whose keys are those actual UUIDs and whose values are exactly `hospitality` or `retail`. Do not include example identifiers or an unrelated database. For the initial provision the mapping is empty; unmapped branches receive shared ERP only. Review the configuration under change control, run `python manage.py check_tenant_installation`, and restart using the reviewed environment. The startup check rejects unknown branches and conflicting existing room, reservation, POS, till and offer records. Treat sector classification as immutable once a branch operates; do not reclassify or delete an operating branch. The mapping is server/operator controlled, not editable by cashiers.
5. Sign in with separate named hospitality and supermarket operating accounts and verify the respective workflows. The server returns only the assigned sector's enabled industry modules and rejects direct cross-sector industry API requests. Existing role, property, outlet and inventory restrictions still apply. Technical setup admins receive shared core only; use an assigned operating manager for sector-specific work. This does not create a new cross-sector management role or consolidated reporting permission.

## Retail go-live

The transaction flags remain off by default. Enable cash, batch/expiry, refund and stock-recovery features only after a separate acceptance review and fiscal-policy confirmation using the existing retail controls; don't enable fictional demo mode for real business. Test actual stock receipts, checkout, settlement, receipt reprint, shift close, return, and finance posting with separate operational accounts. Verify hardware against the intended barcode scanner, scale, cash drawer and thermal printer. No new payment provider, offline checkout or EFRIS integration is added by this change. EFRIS-required live selling is not enabled by the internal-test cash policy. The existing hotel client is not migrated by this setup; a live migration requires a separate reviewed database clone, reconciliation and rollout.

## Manager workspace switcher

A combined installation can now optionally link two **already provisioned, named operating accounts belonging to the same manager**. The top navigation shows the current workspace and branch; approved linked managers can select Hotel or Supermarket without entering credentials again. This is not a permission override or a new combined reporting role.

Only General Manager, Financial Manager and Cost Controller employee accounts qualify. Both accounts must be active, non-technical, have the same supported role and full name, have completed password setup, and be assigned to active branches of opposite sectors. The operator must separately verify that the identities belong to the same person (a matching name alone is not evidence of ownership). Do not link accounts belonging to different people or create duplicate payroll enrollments. Hotel-only and supermarket-only installations retain their normal automatic landing; unlinked staff and cashiers cannot switch.

After migrating the **combined** worker, an authorized deployment administrator can approve the pair:
```sh
python manage.py migrate --noinput
python manage.py manager_workspace_link --hotel <existing-hotel-manager-username> --retail <existing-retail-manager-username> --confirm-same-person
```
Replace the angle-bracket values with the two real usernames. This management command is the grant administration interface for this release; no public grant-entry endpoint exists. Revoke the link when employment or scope changes:
```sh
python manage.py manager_workspace_link --hotel <existing-hotel-manager-username> --revoke
```

Every switch replaces the current token with one belonging to the approved destination account and maintains the original absolute session deadline. Previous credentials for both linked accounts are invalidated (including other devices). Grant revocation, account lifecycle changes, and a fresh password login invalidate switched sessions. The switch is audited with both account and branch IDs. The frontend reloads its authorized workspace to discard stale branch data and does not switch while an open form or guarded document is being edited. Existing sector, role, branch, outlet and financial permissions still govern APIs; the switch does not enable a transaction pilot or EFRIS. Reconcile and test against an isolated combined installation before using real transactions.

## Reuse an existing demonstration installation on Northflank

This option is only for an explicitly retired demonstration/test installation, not live client data or separate companies. The existing Northflank resources `hotel-backend` and `hotel-frontend` can be kept, including the public frontend's existing named HTTP port 3000. Back up the source database, record the current deployment, runtime variables and build settings securely for rollback, and use a **new empty logical PostgreSQL database with its own unique application role** inside the existing add-on only if it permits this and has verified managed TLS. Do not share a logical database or application credentials with the previous installation; never overwrite or drop it. If a dedicated database cannot be created or TLS verification fails, stop and review the infrastructure.

Register the combined tenant against the existing public hostname. Pause access during the cutover and use the dedicated backend Dockerfile `deploy/retail-cloud/Dockerfile.backend` in service `hotel-backend`, internal HTTP port 8000 only. Set its verified cloud configuration to the new dedicated role/database, combined profile, I3 brand if required, and keep all transaction pilots disabled. Perform the normal private bootstrap, migration, cache and binding checks before enabling the normal worker command. Preserve recovery settings privately.

Use `deploy/retail-cloud/Dockerfile.frontend` for `hotel-frontend`, repository-root context, and keep the existing port name and public HTTP port 3000. In addition to the usual frontend tenant ID, exact public hostname, business slug, combined profile and I3 branding, set:

```text
AXIS_REUSE_EXISTING_SERVICES=1
AXIS_GATEWAY_PORT=3000
```

This opt-in is accepted only for a single combined tenant. The gateway binds the public port and uses a separate loopback-only Next.js port 3001; its only permitted private backend in this configuration is `http://hotel-backend:8000`. All default dedicated deployments keep their existing port 8080 and generated worker names. Remove stale public backend URLs/build overrides and check that the existing public hostname did not change. If it changes, stop; the registered host must match the immutable database binding. Run operator acceptance for the new installation before trading. Retain the old database as a rollback point and do not migrate test records unless needed.
