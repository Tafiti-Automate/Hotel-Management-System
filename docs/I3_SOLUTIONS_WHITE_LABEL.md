# I3 Solutions white-label edition

Tafiti AXIS is the default product. **I3 Solutions — Business Management System** is an approved alternative identity using the existing Tafiti AXIS workspace palettes, the I3 wordmark with a landmark icon, and the slogan **Integrity • Insights • Impact**. This is a presentation setting, not a business entitlement, ownership transfer, or tenant migration.

## New tenant in the provider registry

1. Register the client through the provider-only console. Choose **I3 Solutions** under Product branding; choose Hotel, Supermarket or Hotel + supermarket according to the actual business. The registered business name is the client's legal company name, not necessarily I3 Solutions.
2. Provision its dedicated database and worker and review the generated bundle. The worker receives `AXIS_PRODUCT_BRAND=i3`. When the tenant is activated and a new gateway release is rendered, that exact registered hostname has `"brand": "i3"` in frontend-routes.json. Every existing/default tenant keeps Tafiti AXIS without a configuration change.
3. Apply the reviewed routing bundle and verify the expected tenant identity. Sign in with authorized operating staff. Branding is independent of role permissions, industry modules, fiscal policy, and subscription/licensing arrangements.

The equivalent initial CLI registration option is `--brand i3`. Do not edit an active tenant's registry database or reuse another client's database; any conversion of an existing workspace requires a controlled deployment release and explicit client approval.

## Dedicated deployment

For a single-business deployment using the dedicated retail-cloud gateway, configure `AXIS_PRODUCT_BRAND=i3` on both the private worker and the frontend gateway. The gateway adds the brand only to its verified host route. For a standalone non-shared frontend, configure the same runtime environment variable on the frontend and backend, restart them, and use a separate host. Leave it unset on an existing default installation. Do not use a build-time public variable or a query parameter to select a client's brand.

A no-store same-origin endpoint supplies the presentation identity at runtime before the application is shown. The initial static HTML metadata remains neutral; the browser title updates when the approved identity is loaded. The shared frontend selects brand solely from the exact, operator-managed hostname registry; arbitrary hostnames, invalid routes and missing configuration default to the original identity. Brand selection does not grant access or modify company/branch data.

## What is branded

Login and recovery screens, browser title (set from the runtime brand endpoint), loading state, launchpad, sidebar and application footer, desktop notifications, security centre, training screens, thermal internal receipt/diagnostic headers, payroll print views, stock issue/return notes, supplier-payment print view and password-reset email subject/body. I3 changes the product identity only; it inherits the existing login, hospitality and retail workspace colors without a brand-specific palette. The original industry-specific appearance and light/dark preferences remain unchanged. Django admin labels also use the configured identity where that administrative interface is permitted.

Business/legal identity remains in existing organization records, client logos, fiscal identifiers and company-specific documents; those are intentionally NOT renamed to I3. Receipt fiscal notices, stock quantities, user permissions, transaction data and ledger behavior are unchanged. No payment integration or live client deployment is performed by this code change.

Before handing over a client URL, confirm the approved brand/logo usage, configure the actual public hostname and legal business details, complete the usual tenant acceptance review, and verify the requested print hardware. The icon is a text-based I3 brand treatment, not a supplied official vector logo file.
