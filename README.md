# Tafiti AXIS

**Operations software for hotels and supermarkets.** One application connects property operations, point of sale, materials control and financial reporting through role-specific workspaces.

> This README describes the active development/release line, `back$front`. A passing regression suite is not a production deployment or fiscal certification.

## Product overview

| Area | Capabilities |
| --- | --- |
| Hotel operations | Reservations, check-in and folios, front-office billing, housekeeping, and day close |
| Point of sale | Hotel food and beverage workflows, retail checkout, barcode catalogue, returns and reconciliation |
| Procurement | Department requisitions, approvals, stock fulfilment, supplier quotations, purchase orders and receiving |
| Inventory | Store and outlet balances, transfers, returns, stocktaking, expiry and advisory replenishment |
| Finance and HR | Operational postings, financial reports, receivables, fixed assets, payroll and employee access controls |
| Security | Role-based workspaces, scoped data access and recorded audit information |

See the [operational acceptance guide](docs/AXIS_OPERATIONAL_ACCEPTANCE.md) for fictional end-to-end examples.

## Architecture

| Directory | Responsibility |
| --- | --- |
| [frontend](frontend/) | Next.js, React and TypeScript interface |
| [hotel_erp_backend](hotel_erp_backend/) | Django and Django REST Framework API, domain services and tests |
| [deploy](deploy/) | Container and private retail deployment configurations |
| [docs](docs/) | Product workflows, deployment guidance and acceptance evidence |
| [tools](tools/) | Developer, tenant-management and validation utilities |

The deployed database backend is PostgreSQL. The test settings use isolated SQLite and explicitly selected PostgreSQL integrity scenarios. Cloud and LAN retail deployment profiles are available in source and require configuration for each installation.

## Developer verification

Use Python 3.12 and Node.js 22, matching the repository's validation workflows. From a fresh checkout of `back$front`:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r hotel_erp_backend/requirements/dev.txt
export DJANGO_SETTINGS_MODULE=core.settings.test
export PYTHONPATH=hotel_erp_backend
python hotel_erp_backend/manage.py check
python hotel_erp_backend/manage.py makemigrations --check --dry-run
python -m pytest hotel_erp_backend/tests -q
```

In the frontend:

```bash
cd frontend
npm ci
npm test
npm run typecheck
npm run build
```

For a local authenticated browser rehearsal, follow the isolated setup in [Authenticated browser form acceptance](.github/workflows/authenticated-browser-forms.yml). It uses a disposable database and fictional accounts rather than a live tenant.

The [materials control validation workflow](.github/workflows/materials-control-validation.yml) covers backend and PostgreSQL integrity checks. Read the [regression gates](docs/AXIS_REGRESSION_GATES.md) for browser, authorization, finance and stock acceptance requirements.

## Documentation

- [Front-office operations](docs/FRONT_OFFICE_OPERATIONS.md)
- [Procurement intelligence centre](docs/PROCUREMENT_INTELLIGENCE_CENTRE.md)
- [Inventory and stock control](docs/AXIS_INVENTORY_STOCK_CONTROL_UX.md)
- [Retail workspace](docs/AXIS_RETAIL_EVERGREEN.md)
- [Security centre](docs/SECURITY_CENTRE.md)
- [Financial reports](docs/FINANCIAL_REPORTS_ROLLOUT.md)
- [Retail cloud deployment](docs/TAFITI_AXIS_RETAIL_CLOUD_DEPLOYMENT.md)

## Deployment and release boundaries

Deploy matching tested frontend/backend revisions, use a dedicated database and managed secrets, keep backups, inspect the migration plan and rehearse restoration on disposable data. The API exposes `/api/v1/health/` and `/api/v1/ready/`; these endpoints do not establish the deployed commit.

Do not enable live payments, supplier communications, fiscal integrations or client-operated workflows until the corresponding approvals and site-specific acceptance have been completed. Physical scanners, receipt printers, local network outages and fiscal integrations require separate verification. Use only fictional or authorized data in tests and keep credentials outside source control.
