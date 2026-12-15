# D2 — Fictional supermarket cashier demo

The client should use the existing common Tafiti AXIS entry link, business code retail-demo, then the verified dedicated retail login and cashier username retail.cashier. No default password exists; create a unique temporary password during initialization and share it securely. It expires after 24 hours and requires first-login password change. No account or public endpoint is created by committing this code.

## Infrastructure
Use the current isolated tenant provisioning workflow (MT5) on an authorized provider host. Register **Tafiti Retail Demo — FICTIONAL** exactly, slug retail-demo, industry supermarket and full retail (or checkout) preset. Use a real, independently verified DNS/TLS hostname. Provision the private database and worker using the approved build and independent secrets. Do not change the current hotel deployment. An operator using Northflank must independently create the isolated database and service, configure fixed tenant identity/host and migrations, then run bootstrap_tenant and check_tenant_installation. The database name must be axis_<tenant UUID without hyphens>; the existing Docker adapter is not Northflank automation.

## Initialize
On the new private worker, after bootstrap, run:
```sh
python manage.py seed_retail_demo --tenant-id "$AXIS_TENANT_ID" --confirm-fictional
```
Enter a unique 16+ character temporary cashier password when prompted. The seed checks exact fictional company name, matching tenant binding, checkout module, a single branch and only bootstrap administrator, no existing stock, ledger or operational sales. It creates 44 recognizable sample products across five categories, 4,400 units, barcodes (first 10000001), prices, a cashier outlet, synthetic finance/manager/cost roles with unusable passwords, valued opening movements and a balanced approved posted opening journal. It does not create real suppliers, purchases, payment transactions or actual stock. The synthetic prices/tax do not establish legal tax classification. The operation is atomic, rerun does not reset credentials, and does not touch hotel data.

## Demo transaction policy
Initially leave cash disabled to verify catalogue and quote. For **only this fictional workspace**, after verifying seed and authorization, configure a controlled worker runtime release with AXIS_RETAIL_FICTIONAL_DEMO=1, AXIS_RETAIL_CASH_PILOT=1, AXIS_RETAIL_CASH_PAYMENT_METHOD=Fictional demo cash, AXIS_RETAIL_FISCAL_POLICY=internal_test. Never enable these demo settings on an actual operating supermarket. The checkout displays FICTIONAL DEMO. The default provisioning bundle deliberately keeps transaction flags off; a changed bundle is a controlled infrastructure configuration release, not a repeat of the immutable preparation command. Use only fictional tender, no real money or payment providers. Refunds, FEFO, EFRIS and stock recovery remain disabled for this demonstration. Test temporary login setup, second login, search Rice or scan 10000001, quote 4500, open test till, settle fictional cash 5000, verify 500 change, stock reduction, receipt and till closure.

## Common entry
After verifying the public retail workspace, approve activation and deploy actual routing. Set existing frontend runtime AXIS_BUSINESS_PORTAL_HOST=http--hotel-frontend--cjk6g5l2c79y.code.run and AXIS_BUSINESS_DIRECTORY to reviewed business-directory.json (active verified hosts only). Preserve hotel BACKEND_ORIGIN and do not switch its shared frontend flag. Verify the actual common entry, code retail-demo, login, permissions and checkout from a browser before sharing. No live Northflank access is available in the repository tool; actual hosting and credentials remain operator actions.

Tests exercise the seeded cashier's actual first login, catalogue, quote, till and fictional cash settlement with stock reduction. Production readiness, 5,000-SKU performance, additional suppliers, physical hardware and fiscal integration remain separate work.
