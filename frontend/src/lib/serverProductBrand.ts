import {headers} from 'next/headers'
import {resolveProductBrand} from './productBrandRouting'

export async function requestProductBrand() {
  const requestHeaders = await headers()
  return resolveProductBrand(process.env.AXIS_SHARED_FRONTEND==='1',
    process.env.AXIS_TENANT_ROUTES||'', requestHeaders.get('host'), process.env.AXIS_PRODUCT_BRAND)
}
