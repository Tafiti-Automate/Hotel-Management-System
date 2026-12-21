import {resolveProductBrand} from '../../src/lib/productBrandRouting'

export const dynamic='force-dynamic'

// Public presentation data only: never expose host routing entries or tenant secrets.
export function GET(request:Request) {
  const brand=resolveProductBrand(process.env.AXIS_SHARED_FRONTEND==='1',
    process.env.AXIS_TENANT_ROUTES||'',request.headers.get('host'),process.env.AXIS_PRODUCT_BRAND)
  return Response.json({brand:brand.id},{headers:{'Cache-Control':'no-store',Vary:'Host'}})
}
