// The server returns authoritative entitlements for identified tenants.
// Undefined/null means a legacy installation; preserve its existing rules.
export type IndustryModule='core'|'hospitality'|'retail_catalogue'|'retail_checkout'|'retail_returns'|'retail_analytics'|'retail_devices'
export type IndustryAccess={industryModules?:IndustryModule[]|null;deploymentProfile?:'hospitality'|'retail_preview'|'combined'}
export const hospitalityRoutes=new Set(['kitchen-display','pos-operations-management','bar-pos','front-desk-reservations','front-desk-rooms','pos-menu-management','recipes-production','recipes-detail','menu-engineering','pos-control','pos-reconciliation','pos-report-centre','hotel-night-audit','accommodation-billing','housekeeping-centre','maintenance-centre','laundry-centre','minibar-centre','events-centre','recreation-centre','lost-property-centre','membership-centre','delivery-centre','electronic-clearing'])
const retail:Record<string,IndustryModule>={'retail-barcodes':'retail_catalogue','retail-catalogue':'retail_catalogue','retail-checkout':'retail_checkout','retail-returns':'retail_returns','retail-performance':'retail_analytics','retail-devices':'retail_devices','retail-checkout-preview':'retail_devices'}
export function hasIndustryModule(user:IndustryAccess,module:IndustryModule):boolean{
 if(user.industryModules!=null)return user.industryModules.includes(module)
 if(user.deploymentProfile==='combined')return module==='core'
 return module==='core'||(module==='hospitality'?user.deploymentProfile!=='retail_preview':user.deploymentProfile==='retail_preview')
}
export function industryRouteAllowed(user:IndustryAccess,route:string):boolean{
 const required=retail[route]||(hospitalityRoutes.has(route)||route.startsWith('front-office-')?'hospitality':null)
 return !required||hasIndustryModule(user,required)
}
export const hotelFinanceSections=new Set(['hotel_profitability','hotel_department_profitability','hotel_budgets','room_statistics','pos_summary','pos_sales','pos_detailed','pos_kot','event_finance','electronic_evidence','pos_authorizations','cash_reversals','item_returns','deposits','day_close'])

export function isRetailWorkspace(user:IndustryAccess):boolean{
 return user.deploymentProfile==='retail_preview'||(user.deploymentProfile==='combined'&&hasIndustryModule(user,'retail_catalogue'))
}

/** Presentation only; no new route or transaction permissions. On combined installations,
 * only retail routes use the retail layout refinements. Both share the evergreen palette. */
export function retailWorkspaceTheme(user:IndustryAccess,route:string):boolean{
 return isRetailWorkspace(user) && (!hasIndustryModule(user,'hospitality') || route.startsWith('retail-'))
}
