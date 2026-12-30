import {hasIndustryModule,industryRouteAllowed,isRetailWorkspace,type IndustryModule} from './industryModules'

export interface AccessUser {
  industryModules?: IndustryModule[]|null
  deploymentProfile?: 'hospitality' | 'retail_preview' | 'combined'
  role: string
  branchId?: string
  employeeId?: string
  isSuperuser: boolean
  permissions: string[]
}

const routePermissions: Record<string, string[]> = {
  items: ['inventory.view_item'],
  categories: ['inventory.view_category'],
  uoms: ['inventory.view_unitofmeasure', 'inventory.view_itemunitprice'],
  itemUnits: ['inventory.view_itemunitprice'],
  locations: ['inventory.view_storelocation'],
  balances: ['inventory.view_inventorybalance'],
  'stock-on-hand': ['inventory.view_inventorybalance'],
  'store-transfers': ['inventory.view_stocktransfer'],
  'store-inventory': ['inventory.view_stockcount'],
  'store-analysis': ['inventory.view_inventorybalance', 'inventory.view_stockledger'],
  'store-usage': ['inventory.view_stockledger'],
  ledgers: ['inventory.view_stockledger'],
  batches: ['inventory.view_inventorybatch'],
  reorderRules: ['inventory.view_reorderrule'],
  storeRequisitions: ['inventory.view_storerequisition'],
  stockIssues: ['inventory.view_stockissue'],
  storeReturns: ['inventory.view_storereturn'],
  'workflow-stores': ['inventory.view_storerequisition', 'inventory.view_stocktransfer', 'inventory.view_stockcount'],
  'new-store-request': ['inventory.add_storerequisition'],
  'market-lists': ['procurement.add_purchaserequisition'], 
  'incoming-pickup': ['inventory.view_storerequisition'],
  'grn-posting': ['procurement.view_goodsreceiptnote'],
  'transfer-dispatch': ['inventory.view_storerequisition'],
  'approval-inbox': ['inventory.view_storerequisition', 'procurement.view_purchaseorder'],
  'store-purchase-requests': ['inventory.view_storekeeperassignment', 'inventory.view_item'],
  'department-returns-new': ['inventory.view_storereturn'],
  'workflow-consume': ['inventory.view_storerequisition', 'inventory.view_stockissue'],
  suppliers: ['vendors.view_supplier'],
  supplierItems: ['inventory.view_supplieritemprice'],
  requisitions: ['procurement.view_purchaserequisition'],
  orders: ['procurement.view_purchaseorder'],
  grns: ['procurement.view_goodsreceiptnote'],
  inspections: ['procurement.view_goodsinspection'],
  supplierReturns: ['procurement.view_supplierreturn'],
  'workflow-procure': ['procurement.view_purchaserequisition', 'inventory.view_supplieritemprice', 'procurement.view_purchaseorder', 'procurement.view_goodsreceiptnote'],
  approvals: ['approvals.view_approvalworkflow'],
  'workflow-pay': ['finance.view_supplierinvoice', 'finance.view_supplierpayment'],
  'waste-control': ['materials_control.view_wasterecord'],
  'recipes-production': ['materials_control.view_recipe', 'materials_control.view_recipeingredient'],
  'pos-control': ['materials_control.view_posplumapping', 'materials_control.view_posimportbatch'],
  'finance-governance': ['materials_control.view_costcenterbudget', 'materials_control.view_fiscalperiod', 'materials_control.view_budgetoverride'],
  'integration-control': ['materials_control.view_integrationconfig', 'materials_control.view_outletassignment'],
  employees: ['employees.view_employee'],
  departments: ['departments.view_department'],
  'hr-dashboard': ['employees.view_employee', 'departments.view_department'],
  reports: ['inventory.view_inventorybalance', 'inventory.view_stockledger', 'procurement.view_purchaseorder'],
  reportview: ['inventory.view_inventorybalance', 'inventory.view_stockledger', 'procurement.view_purchaseorder'],
  'audit-log': ['audit_logs.view_auditlog'],
  'access-management': ['accounts.view_user', 'auth.view_group'],
  'hotel-profile': ['organization.view_hotel'],
  'front-desk-reservations': ['hospitality.view_reservation'],
  'front-desk-rooms': ['hospitality.view_room', 'hospitality.view_roomtype'],
  'front-office-dashboard': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-arrivals': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-inhouse': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-departures': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-assignments': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-housekeeping': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-guests': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-folios': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-cashier': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-night-audit': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-reports': ['hospitality.view_reservation', 'hospitality.view_room'],
  'front-office-config': ['hospitality.view_reservation', 'hospitality.view_room'],
  'bar-pos': ['hospitality.view_poscheck'],
}

const enterpriseRoleRoutes: Record<string, string[]> = {
  'front-desk-reservations': ['receptionist', 'reservations agent', 'front office manager'],
  'front-desk-rooms': ['front office manager'],
  'front-office-dashboard': ['front office manager'],
  'front-office-arrivals': ['front office manager'],
  'front-office-inhouse': ['front office manager'],
  'front-office-departures': ['front office manager'],
  'front-office-assignments': ['front office manager'],
  'front-office-housekeeping': ['front office manager'],
  'front-office-guests': ['front office manager'],
  'front-office-folios': ['front office manager'],
  'front-office-cashier': ['front office manager'],
  'front-office-night-audit': ['front office manager'],
  'front-office-reports': ['front office manager'],
  'front-office-config': ['front office manager'],
  'bar-pos': ['bartender', 'waiter', 'bar supervisor', 'cashier'],
  'hr-payroll': ['hr manager', 'payroll officer', 'financial manager', 'financial controller'],
  'hr-affectors': ['hr manager', 'payroll officer'],
  'hr-advances': ['hr manager', 'payroll officer', 'financial manager', 'financial controller'],
  'hr-attendance': ['hr manager', 'payroll officer'],
  'hr-shifts': ['hr manager', 'payroll officer'],
  'hr-leave': ['hr manager', 'payroll officer'],
  'hr-calendar': ['hr manager', 'payroll officer'],
  'hr-documents': ['hr manager', 'payroll officer'],
  'purchasing-workbench': ['procurement officer', 'procurement manager'],
  'purchasing-quotes': ['procurement officer', 'procurement manager', 'cost controller'],
  'purchasing-pr-new': ['department head'],
  'purchasing-order-detail': ['procurement officer', 'procurement manager', 'financial manager', 'general manager'],
  'receiving-po-detail': ['receiving clerk'],
  'receiving-return-new': ['cost controller'],
  'supplier-return-report': ['store keeper', 'receiving clerk'],
  'department-returns-new': ['store keeper'],
  'finance-invoice-matching': ['accounts payable clerk', 'financial manager'],
  'finance-budgets': ['financial manager'],
  'finance-period-close': ['financial manager'],
  'admin-cost-centers': ['system administrator'],
  'admin-authorisation-rules': ['system administrator'],
  'admin-articles': ['system administrator'],
  'stocktake-sheet': ['cost controller'],
  'store-inventory': ['cost controller'],
  'store-analysis': ['cost controller'],
  'store-usage': ['cost controller'],
  'stocktake-variance': ['cost controller', 'financial manager'],
  'month-end-stocktake': ['cost controller', 'financial manager'],
  'recipes-detail': ['department head', 'cost controller'],
  'pos-reconciliation': ['cost controller'],
  'waste-new': ['department supervisor', 'outlet supervisor', 'supervisor'],
}
const adminAllowedRoutes = new Set([
  'dashboard','hr-dashboard', 'integration-control', 'access-management', 'audit-log',
  'hotel-profile', 'admin-cost-centers', 'admin-authorisation-rules','admin-articles', 'front-desk-rooms',
  'locations', 'categories', 'items', 'uoms', 'itemUnits', 'employees', 'departments',
  'suppliers','supplierItems', 'reports','reportview',
])

const hrApps = new Set(['employees', 'departments', 'accounts'])

const strictRoleRoutes: Record<string, Set<string>> = {
  receptionist: new Set(['front-desk-reservations']),
  'reservations agent': new Set(['front-desk-reservations']),
  'front office manager': new Set(['front-office-dashboard', 'front-desk-rooms', 'front-desk-reservations', 'front-office-arrivals', 'front-office-inhouse', 'front-office-departures', 'front-office-assignments', 'front-office-housekeeping', 'front-office-guests', 'front-office-folios', 'front-office-cashier', 'front-office-night-audit', 'front-office-reports', 'front-office-config']),
  bartender: new Set(['bar-pos']),
  waiter: new Set(['bar-pos']),
  cashier: new Set(['bar-pos']),
  'bar supervisor': new Set(['bar-pos']),
  'department supervisor': new Set([ 'waste-new', 'dashboard', 'detail', 'workflow-stores', 'new-store-request', 'incoming-pickup', 'waste-control']),
  'outlet supervisor': new Set([ 'waste-new', 'dashboard', 'detail', 'workflow-stores', 'new-store-request', 'incoming-pickup', 'waste-control']),
  supervisor: new Set([ 'waste-new', 'dashboard', 'detail', 'workflow-stores', 'new-store-request', 'incoming-pickup', 'waste-control']),
  'department head': new Set([ 'market-lists', 'purchasing-pr-new', 'recipes-detail', 'purchasing-order-detail','dashboard', 'detail', 'workflow-stores', 'waste-control', 'recipes-production', 'reports', 'reportview']),
  'store keeper': new Set([ 'supplier-return-report', 'department-returns-new','dashboard', 'detail', 'workflow-stores', 'grn-posting', 'transfer-dispatch', 'stock-on-hand', 'batches', 'store-transfers', 'locations', 'store-purchase-requests']),
  'cost controller': new Set(['stock-on-hand', 'batches', 'receiving-return-new', 'locations', 'departments', 'purchasing-quotes', 'pos-reconciliation', 'recipes-detail', 'stocktake-variance', 'month-end-stocktake', 'store-inventory', 'stocktake-sheet', 'store-analysis', 'store-usage','dashboard', 'detail', 'workflow-stores', 'waste-control', 'recipes-production', 'pos-control', 'items', 'categories', 'uoms', 'itemUnits', 'suppliers', 'supplierItems', 'reports', 'reportview', 'menu-engineering']),
  'procurement manager': new Set([ 'purchasing-workbench', 'purchasing-quotes', 'purchasing-order-detail','dashboard', 'detail', 'workflow-procure', 'reports', 'reportview']),
  'procurement officer': new Set([ 'purchasing-workbench', 'purchasing-quotes', 'purchasing-order-detail','dashboard', 'detail', 'workflow-procure', 'reports', 'reportview']),
  'financial manager': new Set([ 'hr-payroll', 'hr-advances', 'finance-invoice-matching', 'finance-budgets', 'finance-period-close', 'purchasing-order-detail', 'stocktake-variance','month-end-stocktake','dashboard', 'detail', 'workflow-procure', 'approval-inbox', 'workflow-pay', 'finance-governance', 'reports', 'reportview', 'menu-engineering']),
  'accounts payable clerk': new Set([ 'finance-invoice-matching','dashboard', 'detail', 'workflow-pay', 'reports', 'reportview']),
  'general manager': new Set([ 'workflow-pay', 'purchasing-order-detail','dashboard', 'detail', 'workflow-procure', 'approval-inbox', 'reports', 'reportview', 'menu-engineering']),
  'receiving clerk': new Set([ 'supplier-return-report', 'receiving-po-detail','dashboard', 'detail', 'workflow-procure', 'reports', 'reportview']),
}

export const roleReportIds: Record<string, string[]> = {
  'department head': ['departmentRequests', 'storeIssues'],
  'store keeper': [],
  'cost controller': [
    'departmentRequests', 'storeIssues', 'valuation', 'aging', 'lowstock', 'procurement', 'supplierPriceChanges', 'supplier',
    'purchasePrices', 'purchaseStatisticsItem', 'reorderProposal', 'purchaseStatisticsSupplier',
    'purchaseReceivingDeviation', 'abcAnalysis', 'priceVariance', 'receiptsJournal',
    'salesOverview', 'salesStatistics', 'salesActivity', 'articlePotentialUsage', 'menuEngineering',
    'requirementsUsage', 'costOfSalesLocation', 'warehouseStatistics', 'costCenterComparison',
    'dailyFood', 'groupAnalysis', 'majorGroupLists', 'monthlyReport', 'lastEstimate',
  ],
  'procurement manager': [
    'purchaseRequisitions', 'procurement', 'purchaseOrders', 'goodsReceipts', 'pendingActions',
    'exceptions', 'approvalTrail', 'supplierPriceChanges', 'directWorkspace', 'supplier',
    'purchasePrices', 'purchaseStatisticsItem', 'reorderProposal', 'purchaseStatisticsSupplier',
    'purchaseReceivingDeviation', 'abcAnalysis', 'priceVariance', 'receiptsJournal', 'requirementsUsage', 'lastEstimate',
  ],
  'procurement officer': [
    'purchaseRequisitions', 'procurement', 'purchaseOrders', 'goodsReceipts', 'pendingActions',
    'exceptions', 'approvalTrail', 'supplierPriceChanges', 'directWorkspace', 'supplier',
    'purchasePrices', 'purchaseStatisticsItem', 'reorderProposal', 'purchaseStatisticsSupplier',
    'purchaseReceivingDeviation', 'abcAnalysis', 'priceVariance', 'receiptsJournal', 'requirementsUsage', 'lastEstimate',
  ],
  'financial manager': [
    'procurement', 'purchaseOrders', 'goodsReceipts', 'pendingActions', 'exceptions',
    'approvalTrail', 'managementSummary', 'purchasePrices', 'purchaseStatisticsItem',
    'purchaseStatisticsSupplier', 'purchaseReceivingDeviation', 'receiptsJournal', 'supplierInvoices',
    'salesOverview', 'salesStatistics', 'salesTaxAnalysis', 'salesActivity', 'articlePotentialUsage',
    'menuEngineering', 'costOfSalesLocation', 'costCenterComparison', 'dailyFood', 'groupAnalysis',
    'fbResult', 'monthlyReport', 'lastEstimate', 'fbBudget',
  ],
  'accounts payable clerk': [
    'purchaseOrders', 'goodsReceipts', 'pendingActions', 'exceptions',
    'purchaseReceivingDeviation', 'receiptsJournal', 'supplierInvoices',
  ],
  'general manager': [
    'managementSummary', 'procurement', 'purchaseOrders', 'goodsReceipts', 'valuation',
    'consumption', 'pendingActions', 'exceptions', 'approvalTrail', 'purchasePrices',
    'purchaseStatisticsItem', 'reorderProposal', 'purchaseStatisticsSupplier', 'purchaseReceivingDeviation',
    'abcAnalysis', 'priceVariance', 'receiptsJournal', 'supplierInvoices', 'salesOverview',
    'salesStatistics', 'salesTaxAnalysis', 'salesActivity', 'articlePotentialUsage', 'menuEngineering',
    'requirementsUsage', 'costOfSalesLocation', 'warehouseStatistics', 'costCenterComparison',
    'dailyFood', 'groupAnalysis', 'majorGroupLists', 'fbResult', 'monthlyReport', 'lastEstimate', 'fbBudget',
  ],
  'receiving clerk': ['purchaseOrders', 'goodsReceipts', 'pendingActions', 'exceptions', 'directWorkspace', 'receiptsJournal'],
}

const materialsSharedReports = ["purchasePrices", "purchaseStatisticsItem", "reorderProposal", "purchaseStatisticsSupplier", "purchaseReceivingDeviation", "abcAnalysis", "priceVariance", "receiptsJournal", "purchaseOrders", "supplierInvoices", "goodsReceipts", "stockMovementControl", "movement", "consumption", "salesOverview", "salesStatistics", "salesTaxAnalysis", "salesActivity", "articlePotentialUsage", "menuEngineering", "requirementsUsage", "costOfSalesLocation", "warehouseStatistics", "costCenterComparison", "dailyFood", "groupAnalysis", "majorGroupLists", "fbResult", "monthlyReport", "lastEstimate", "fbBudget", "issueDeviation", "issueDeviationReason", "requestTransfer", "monthlyStoreBalance", "dailyOutOfStock", "stockForecast", "articleDocumentHistory", "bookingJournal", "stockCover", "stockTakeLinewise", "usageStatistics", "consumptionInventory"]
for (const role of ['cost controller', 'financial manager']) {
  roleReportIds[role] = Array.from(new Set([...roleReportIds[role], ...materialsSharedReports]))
}

// The API independently enforces these exact report entitlements and property scope.
for (const role of ['cost controller', 'f&b cost controller', 'financial manager', 'financial controller', 'general manager']) {
  roleReportIds[role] = [...new Set([...(roleReportIds[role] || []), 'consumptionVariance', 'stockLossExceptions', 'menuCostIntelligence', 'supplierDeliveryPerformance', 'supplierOrderPriceTrend'])]
}
for (const role of ['procurement manager', 'procurement officer']) {
  roleReportIds[role] = [...new Set([...roleReportIds[role], 'supplierDeliveryPerformance', 'supplierOrderPriceTrend'])]
}

export function reportIdsForUser(user: AccessUser): string[] {
  if (user.isSuperuser || roleKey(user) === 'system administrator') return ['*']
  return roleReportIds[roleKey(user)] || []
}

export function canViewReport(user: AccessUser, reportId: string): boolean {
  const allowed = reportIdsForUser(user)
  return allowed.includes('*') || allowed.includes(reportId)
}

export function hasReportAccess(user: AccessUser): boolean {
  const allowed = reportIdsForUser(user)
  return allowed.includes('*') || allowed.length > 0
}

/** Canonical role identifier used consistently by navigation and authorization. */
export function roleKey(user: Pick<AccessUser, 'role'>): string {
  return String(user.role || '').trim().toLowerCase().replace(/[\s_-]+/g, ' ')
}

export function isStoresManager(user: Pick<AccessUser, 'role'>): boolean {
  return roleKey(user) === 'store keeper'
}

const retailPreviewRoles = new Set(['cashier','general manager','financial manager','cost controller','system administrator'])
const hospitalityOnly = new Set(['kitchen-display','pos-operations-management','bar-pos','front-desk-reservations','front-desk-rooms','pos-menu-management','recipes-production','recipes-detail','menu-engineering','pos-control','pos-reconciliation','pos-report-centre','hotel-night-audit','accommodation-billing','housekeeping-centre','maintenance-centre','laundry-centre','minibar-centre','events-centre','recreation-centre','lost-property-centre','membership-centre','delivery-centre'])

export function canAccessRoute(user: AccessUser, route: string): boolean {
  if((user.industryModules!=null||user.deploymentProfile==='combined')&&!industryRouteAllowed(user,route))return false
  const role = roleKey(user)
  if(route==='batches')return !user.isSuperuser && Boolean(user.branchId&&user.employeeId) && hasIndustryModule(user,'core') && ['cost controller','store keeper'].includes(role) && user.permissions.includes('inventory.view_inventorybatch')
  if(route==='procurement-intelligence')return !user.isSuperuser && Boolean(user.branchId&&user.employeeId) && hasIndustryModule(user,'core') && ['cost controller','procurement manager'].includes(role)
  if (route === 'retail-devices') return isRetailWorkspace(user) && (user.isSuperuser || retailPreviewRoles.has(role))
  if (route === 'retail-performance') return isRetailWorkspace(user) && !user.isSuperuser && ['general manager','financial manager','cost controller'].includes(role)
  if (route === 'retail-returns') return isRetailWorkspace(user) && !user.isSuperuser && ['cashier','general manager','cost controller'].includes(role)
  if (route === 'retail-checkout') return isRetailWorkspace(user) && !user.isSuperuser && role === 'cashier'
  if (route === 'retail-barcodes') return isRetailWorkspace(user) && !user.isSuperuser && role === 'cost controller'
  if (route === 'retail-catalogue') return isRetailWorkspace(user) && !user.isSuperuser && ['cashier','cost controller','financial manager','general manager'].includes(role)
  if (route === 'retail-checkout-preview') return isRetailWorkspace(user) && (user.isSuperuser || retailPreviewRoles.has(role))
  if (isRetailWorkspace(user) && (hospitalityOnly.has(route) || route.startsWith('front-office-'))) return false
  if (isRetailWorkspace(user) && role === 'cashier') return false
  if (route === 'front-office-guest-services') {
    if (user.isSuperuser || !user.branchId || !user.employeeId || !hasIndustryModule(user,'hospitality')) return false
    if (['receptionist','front office manager'].includes(role)) return user.permissions.includes('hospitality.view_reservation')
    return ['housekeeping supervisor','engineering supervisor','laundry supervisor','f&b manager','general manager'].includes(role)
  }
  if (route === 'front-office-folios' || route === 'front-office-cashier') {
    if (user.isSuperuser || !user.branchId || !user.employeeId || !hasIndustryModule(user,'hospitality')) return false
    return ['front office manager','financial manager','general manager'].includes(role) || (route==='front-office-folios' && role==='receptionist')
  }
  // Expose existing role-specific hospitality workspaces; keep server role and permissions authoritative.
  if(route==='kitchen-display')return !user.isSuperuser && Boolean(user.branchId&&user.employeeId) && role==='chef' && hasIndustryModule(user,'hospitality') && user.permissions.includes('hospitality.view_kitchenorderticket') && user.permissions.includes('hospitality.change_kitchenorderticket')
  if(route==='pos-operations-management')return !user.isSuperuser && Boolean(user.branchId&&user.employeeId) && ['f&b manager','bar supervisor'].includes(role) && hasIndustryModule(user,'hospitality') && user.permissions.includes('hospitality.view_postable') && user.permissions.includes('hospitality.view_posmembership') && user.permissions.includes('hospitality.view_posreservation')
  const departmentRoutes: Record<string,string> = {'engineering supervisor':'maintenance-centre','laundry supervisor':'laundry-centre','minibar supervisor':'minibar-centre','banquet & events supervisor':'events-centre','recreation supervisor':'recreation-centre'}
  if (departmentRoutes[role]) return !user.isSuperuser && route === departmentRoutes[role]
  if (route === 'security-centre') return Boolean(user.isSuperuser || role === 'system administrator')
  if (route === 'employee-access-requests') return user.isSuperuser||['system administrator','hr manager'].includes(role)
  if (route === 'pos-menu-management') return !user.isSuperuser && role==='cost controller' && user.permissions.includes('materials_control.view_recipe')
  if (route === 'usage-groups') return !user.isSuperuser && role === 'cost controller'
  if (route === 'electronic-clearing') return !user.isSuperuser && ['financial manager','general manager'].includes(role)
  if (route === 'account-mapping') return !user.isSuperuser && ['financial manager','general manager'].includes(role)
  if (route === 'chart-centre') return !user.isSuperuser && ['financial manager','general manager'].includes(role)
  if (route === 'maintenance-centre') return !user.isSuperuser && ["front office manager","housekeeping supervisor","general manager"].includes(role)
  if (route === 'laundry-centre') return !user.isSuperuser && ["housekeeping supervisor","front office manager","general manager"].includes(role)
  if (route === 'minibar-centre') return !user.isSuperuser && ["housekeeping supervisor","front office manager","receptionist","general manager"].includes(role)
  if (route === 'events-centre') return !user.isSuperuser && ["f&b manager","front office manager","receptionist","general manager"].includes(role)
  if (route === 'recreation-centre') return !user.isSuperuser && ["f&b manager","front office manager","receptionist","general manager"].includes(role)
  if (route === 'lost-property-centre') return !user.isSuperuser && ["receptionist","front office manager","housekeeping supervisor","general manager"].includes(role)
  if (route === 'housekeeping-centre') return !user.isSuperuser && ['housekeeper','housekeeping supervisor','front office manager','receptionist','general manager'].includes(role)
  if (route === 'front-office-booking-centre') return !user.isSuperuser && ['front office manager','receptionist','financial manager','general manager'].includes(role)
  if (route === 'front-office-billing-windows') return !user.isSuperuser && ['front office manager','receptionist','financial manager','general manager'].includes(role)
  if (route === 'front-office-day-close') return !user.isSuperuser && ['front office manager','financial manager','general manager'].includes(role)
  if (route === 'hotel-night-audit') return !user.isSuperuser && ['financial manager','general manager','front office manager'].includes(role)
  if (route === 'accommodation-billing') return !user.isSuperuser && ['financial manager','general manager','front office manager','receptionist'].includes(role)
  if (route === 'membership-centre') return !user.isSuperuser && ['financial manager','general manager','front office manager','receptionist'].includes(role)
  if (route === 'delivery-centre') return !user.isSuperuser && ['financial manager','general manager','bar supervisor'].includes(role)
  if (route === 'pos-report-centre') return !user.isSuperuser && ['cost controller','financial manager','general manager'].includes(role)
  if (route === 'financial-reports') return !user.isSuperuser && ['cost controller', 'financial manager', 'general manager'].includes(role)
  // IT may configure and inspect master data, never operate financial or stock transactions.
  if (user.isSuperuser || role === 'system administrator') return adminAllowedRoutes.has(route)
  const requiredRoles = enterpriseRoleRoutes[route]
  if (requiredRoles && !requiredRoles.includes(role)) return false
  const strict = strictRoleRoutes[role]
  if (strict && !strict.has(route)) return false

  if (requiredRoles && (route === 'front-desk-reservations' || route === 'bar-pos')) {
    return routePermissions[route].some(permission => user.permissions.includes(permission))
  }
  if (requiredRoles) return true
  if (route === 'new-store-request' || route === 'incoming-pickup') {
    return ['department supervisor', 'outlet supervisor', 'supervisor'].includes(roleKey(user))
  }
  if (route === 'grn-posting' || route === 'transfer-dispatch') {
    return roleKey(user) === 'store keeper'
  }
  if (route === 'menu-engineering') {
    return ['cost controller', 'financial manager', 'general manager'].includes(roleKey(user))
      && canViewReport(user, 'menuEngineering')
  }
  if (route === 'approval-inbox') {
    return ['department head', 'financial manager', 'general manager'].includes(roleKey(user))
  }
  if (route === 'workflow-stores') {
    return ['department supervisor', 'outlet supervisor', 'supervisor', 'department head', 'cost controller', 'store keeper'].includes(role)
  }
  if (route === 'stock-on-hand' && !['store keeper', 'cost controller'].includes(role)) return false
  if (route === 'store-purchase-requests' && role !== 'store keeper') return false
  if (route === 'storeRequisitions') return false
  // Catalogue group ownership is explicitly assigned to the Cost Controller
  // role, even if its Django permission template has not yet been synced.
  // The API verifies actual server-side role membership before any writes.
  if (route === 'categories' && role === 'cost controller') return true
  if (route === 'dashboard' || route === 'detail') return true
  if (route === 'reports' || route === 'reportview') return hasReportAccess(user)
  const required = routePermissions[route]
  return required ? required.some((permission) => user.permissions.includes(permission)) : false
}

export function canAccessModule(user: AccessUser, module: 'operations' | 'hr'): boolean {
  if (user.isSuperuser || roleKey(user) === 'system administrator') return true
  const hasHR = user.permissions.some((permission) => hrApps.has(permission.split('.')[0]))
  const hasOperations = user.permissions.some((permission) => !hrApps.has(permission.split('.')[0]))
  return module === 'hr' ? hasHR : hasOperations || !user.permissions.length
}

export function operationsLandingFor(user: AccessUser): { route: string; crumb: string } {
  const role = roleKey(user)
  const roleLanding: Record<string, { route: string; crumb: string }> = {
    'hr manager': { route: 'hr-dashboard', crumb: 'Human Resources' },
    'payroll officer': { route: 'hr-dashboard', crumb: 'Human Resources' },
    'department supervisor': { route: 'dashboard', crumb: 'Department dashboard' },
    'outlet supervisor': { route: 'dashboard', crumb: 'Outlet dashboard' },
    supervisor: { route: 'dashboard', crumb: 'Department dashboard' },
    'department head': { route: 'dashboard', crumb: 'Department approvals dashboard' },
    'store keeper': { route: 'dashboard', crumb: 'Store Keeper dashboard' },
    'cost controller': { route: 'dashboard', crumb: 'Cost Controller dashboard' },
    'procurement manager': { route: 'dashboard', crumb: 'Procurement dashboard' },
    'procurement officer': { route: 'dashboard', crumb: 'Procurement dashboard' },
    'system administrator': { route: 'dashboard', crumb: 'System administration' },
    'financial manager': { route: 'dashboard', crumb: 'Financial approvals dashboard' },
    'accounts payable clerk': { route: 'workflow-pay', crumb: 'Supplier invoices & payment' },
    'general manager': { route: 'dashboard', crumb: 'Final approvals dashboard' },
    'receiving clerk': { route: 'dashboard', crumb: 'Receiving dashboard' },
    receptionist: { route: 'front-desk-reservations', crumb: 'Reception desk' },
    'reservations agent': { route: 'front-desk-reservations', crumb: 'Reservations desk' },
    'front office manager': { route: 'front-office-dashboard', crumb: 'Front Office Dashboard' },
    housekeeper: { route: 'housekeeping-centre', crumb: 'My cleaning assignments' },
    'housekeeping supervisor': { route: 'housekeeping-centre', crumb: 'Housekeeping Management' },
    'engineering supervisor': {route:'maintenance-centre',crumb:'Engineering & Maintenance'},
    'laundry supervisor': {route:'laundry-centre',crumb:'Laundry & Linen'},
    'minibar supervisor': {route:'minibar-centre',crumb:'Minibar Management'},
    'banquet & events supervisor': {route:'events-centre',crumb:'Conference & Events'},
    'recreation supervisor': {route:'recreation-centre',crumb:'Recreation & Wellness'},
    chef: { route: 'kitchen-display', crumb: 'Kitchen queue' },
    'f&b manager': { route: 'pos-operations-management', crumb: 'Restaurant & bar management' },
    bartender: { route: 'bar-pos', crumb: 'Bar POS' },
    waiter: { route: 'bar-pos', crumb: 'Restaurant orders' },
    cashier: { route: 'bar-pos', crumb: 'Cashier POS register' },
    'bar supervisor': { route: 'bar-pos', crumb: 'Bar supervisor' },
  }
  if (isRetailWorkspace(user) && role === 'cashier') {
    for(const [route,crumb] of [['retail-checkout','Retail checkout'],['retail-catalogue','Retail catalogue'],['retail-devices','POS diagnostics']])if(canAccessRoute(user,route))return {route,crumb}
  }
  if (isRetailWorkspace(user) && ['general manager','financial manager','cost controller'].includes(role) && canAccessRoute(user,'retail-performance')) return {route:'retail-performance',crumb:'Sales dashboard'}
  const preferred = roleLanding[role]
  if (preferred && canAccessRoute(user, preferred.route)) return preferred
  const candidates = [
    ['workflow-procure', 'Procurement to receiving'],
    ['workflow-pay', 'Supplier invoices & payment'],
    ['requisitions', 'Purchase requisitions'],
  ]
  const match = candidates.find(([route]) => canAccessRoute(user, route))
  return match ? { route: match[0], crumb: match[1] } : { route: 'dashboard', crumb: 'Operations dashboard' }
}

export function canSwitchModules(user: AccessUser): boolean {
  const administrator = user.isSuperuser || roleKey(user) === 'system administrator'
  return administrator && canAccessModule(user, 'operations') && canAccessModule(user, 'hr')
}

export function canSwitchBranches(user: AccessUser): boolean {
  return user.isSuperuser || ['system administrator', 'financial manager', 'general manager'].includes(roleKey(user))
    || user.permissions.includes('departments.change_branch')
}
