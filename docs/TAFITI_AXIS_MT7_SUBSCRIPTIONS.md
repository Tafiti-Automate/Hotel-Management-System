# Provider subscriptions retired — direct business administration

Tafiti AXIS does not require a subscription, plan, trial, renewal, invoice or provider payment to register, configure or activate a business. The private provider console and CLI select operational modules directly by industry. Hotel, supermarket and retail shop default to their full industry module suite; reduced compatible configurations are optional.

The former subscription console, write endpoints and billing implementation have been removed. New registries do not create the former provider billing tables. Existing registries retain those tables and records unchanged as historical commercial evidence; no migration deletes or rewrites them. Take a secure backup of the private registry before upgrading, and retain historic records according to the provider's record-retention requirements. The registry application does not use those records for access decisions. Do not use an older application version to create new subscription records.

This change does not alter client operational accounting, guest invoices, supplier payments, supermarket receipts, payroll, tax reporting or financial journals. Client finance remains independent.

## Onboard a business

Use the private navy provider console described in [MT4](TAFITI_AXIS_MT4_PROVIDER_CONSOLE.md). Register a company name, business code, industry, module configuration, exact public hostname and unique opaque database reference. Select the full suite by default; the same choices are available through the existing registry CLI's optional `--preset` argument. Module choice remains locked once provisioning/adoption begins or the business is activated; live changes need a controlled upgrade.

Provision a dedicated worker and database using [MT5](TAFITI_AXIS_MT5_PROVISIONING.md), verify actual isolation and readiness, and record a manual activation decision. Generate and deploy the controlled routing release; publish the active business code through the [common entry portal](TAFITI_AXIS_D1_COMMON_BUSINESS_ENTRY.md). Registry approval is not itself a live deployment. Suspension remains a manual operational/security decision requiring a controlled routing change, never a subscription-expiry action.

The existing hotel remains on its current deployment until its own reviewed cutover. Retail transaction gates remain off until operational acceptance. See [MT9](TAFITI_AXIS_MT9_ACCEPTANCE.md) for release requirements. Separate independent businesses use separate databases and private workers; combined hotel-and-supermarket operations inside one company database are not yet supported.

## Upgrade verification

Run `python3 -m unittest discover -s tools/tenant_platform -v` on the release checkout. The suite checks direct registration, industry module selection, disabled commercial endpoints, legacy record preservation, independent routing and the existing provisioning/adoption restrictions. Production gateway, infrastructure and business acceptance remain required.
