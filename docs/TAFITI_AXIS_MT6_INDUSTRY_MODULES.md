# MT6 — Industry module configuration

Provider registry supports initial module presets selected before provisioning. Existing registrations and default prepared bundles retain their previous full-industry behavior. Existing non-tenant hotel and retail deployments remain legacy and unaffected. The new configuration is immutable after preparation or activation; runtime removal of transactional modules is intentionally not supported.

| Preset | Entitlements |
|---|---|
| hotel_full | Shared ERP + whole hospitality suite |
| shared_only | Shared ERP |
| retail_catalogue | Shared ERP + catalogue + device diagnostics |
| retail_checkout | Catalogue + checkout + returns + diagnostics + shared ERP |
| retail_full | All of the above + retail performance |

Shared ERP remains available under existing employee permissions. Hospitality front office, POS, settlement and linked finance evidence are grouped for dependency safety. Checkout includes returns; optional analytics can be omitted. Provider console detail includes a validated selection and audit event. CLI: registry.py --registry <private-db> modules <slug> --preset retail_checkout --operator <operator>. Preparation serializes against configuration changes. New worker setting AXIS_MODULE_PRESET is derived from the selected configuration; invalid industry/preset combinations and inconsistent live pilot flags fail at startup. Worker returns industry_modules and tenant_id with authenticated identity. Frontend route checks intersect entitlements with existing roles; session authority changes on tenant/module change. Finance selector omits designated hotel-specific reports for entitled tenants. Backend middleware denies direct requests to hospitality APIs, hotel-specific finance endpoints, selected materials POS/recipe routes and disabled retail API families; tenant Django admin blocked; retail generic sales mutations blocked. Shared reports, accounting, stock and role authorization remain existing behavior, not individually licensable yet. No mixed-industry tenant support, individual hospitality module toggling, billing, live upgrade or downgrade, or blanket authorization of every shared report. A future audited upgrade mechanism must reconcile open tills, refunds, journals and other dependencies before changing existing entitlements. No live client environment modified. Tests cover preset validation, API boundary, navigation, session authority, initial configuration lock and provisioning configuration. CI required.
