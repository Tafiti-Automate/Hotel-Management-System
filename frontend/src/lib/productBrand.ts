/** Approved product identities. Product branding is presentation, never authority. */
export const PRODUCT_NAME = 'Tafiti AXIS'
export const PRODUCT_DESCRIPTION = 'Integrated Business Management System'
export const PRODUCT_PUBLISHER = 'Tafiti Automate'
export type ProductBrandId = 'tafiti' | 'i3'
export type ProductBrand = { id: ProductBrandId; name: string; wordmark: string; description: string; footer: string; slogan: string; primary: string; accent: string }
const BRANDS: Record<ProductBrandId, ProductBrand> = {
  tafiti: { id:'tafiti', name:PRODUCT_NAME, wordmark:PRODUCT_NAME, description:PRODUCT_DESCRIPTION, footer:'Powered by '+PRODUCT_PUBLISHER, slogan:'', primary:'#36514B', accent:'#D8B46C' },
  i3: { id:'i3', name:'I3 Solutions', wordmark:'I3 SOLUTIONS', description:'Business Management System', footer:'Integrity • Insights • Impact', slogan:'Smart Business Management. Better Control. Better Decisions.', primary:'#102C44', accent:'#70C4E7' },
}
export function productBrand(value: unknown): ProductBrand { return BRANDS[value==='i3'?'i3':'tafiti'] }
/** Imperative document/print helpers read the same server-rendered identity as React. */
export function browserProductBrand(): ProductBrand {
  return productBrand(typeof document==='undefined'?undefined:document.documentElement.dataset.productBrand)
}
