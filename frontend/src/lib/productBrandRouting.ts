import {productBrand} from './productBrand'
import {tenantRoute} from './tenantRouting'

/** The trusted host-to-tenant map is the only branding authority in shared mode.
 * A dedicated frontend may set AXIS_PRODUCT_BRAND at runtime. */
export function resolveProductBrand(shared:boolean, routes:string, host:string|null, dedicated:unknown) {
  if (!shared) return productBrand(dedicated)
  const route = tenantRoute(routes, host, host ? 'https://'+host : null)
  return productBrand(route?.brand)
}
