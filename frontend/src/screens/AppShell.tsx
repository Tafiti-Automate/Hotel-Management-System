import {useProductBrand} from '../state/ProductBrandContext'
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from 'react'
import { getSessionGeneration } from '../lib/api'
import { workspaceScope,readWorkspaceScroll,writeWorkspaceScroll } from '../features/shared/registerContinuity'
import { useApp } from '../state/AppContext'
import { workspaceAvailable } from '../features/shared/workspaceIsolation'
import Sidebar from '../components/Sidebar'
import Header from '../components/Header'
import ConnectionNotice from '../components/ConnectionNotice'
import WorkspaceErrorBoundary from '../components/WorkspaceErrorBoundary'
import Dashboard from './DashboardV2'
// A guest billing screen must be available as soon as the authenticated shell is loaded.
import AccommodationBilling from './AccommodationBilling'
import { canAccessRoute, operationsLandingFor } from '../lib/access'
import { retailWorkspaceTheme } from '../lib/industryModules'
import { DocumentDrawerProvider, EnterpriseDocumentHotspots } from '../features/enterprise/workspaceKit'

const ListView = lazy(() => import('./ListView'))
const EmployeeDirectory = lazy(() => import('./EmployeeDirectory'))
const DetailView = lazy(() => import('./DetailView'))
const FinancialReports = lazy(() => import('./FinancialReports'))
const ChartCentre = lazy(() => import('./ChartCentre'))
const AccountMapping = lazy(() => import('./AccountMapping'))
const ElectronicClearing = lazy(() => import('./ElectronicClearing'))
const Reports = lazy(() => import('./Reports'))
const ProcurementIntelligenceCentre = lazy(() => import('./ProcurementIntelligenceCentre'))
const POSReportCentre = lazy(() => import('./POSReportCentre'))
const MembershipCentre = lazy(() => import('./MembershipDelivery').then(m=>({default:m.MembershipCentre})))
const DeliveryCentre = lazy(() => import('./MembershipDelivery').then(m=>({default:m.DeliveryCentre})))
const ReportView = lazy(() => import('./ReportView'))
const HotelProfile = lazy(() => import('./HotelProfile'))
const RetailCheckoutPreview = lazy(() => import('./RetailCheckoutPreview'))
const RetailCatalogue = lazy(() => import('./RetailCatalogue'))
const RetailBarcodeCentre = lazy(() => import('./RetailBarcodeCentre'))
const RetailCheckout = lazy(() => import('./RetailCheckout'))
const RetailReturns = lazy(() => import('./RetailReturns'))
const RetailPerformance = lazy(() => import('./RetailPerformance'))
const RetailDevices = lazy(() => import('./RetailDevices'))
const WorkflowHub = lazy(() => import('./WorkflowHub'))
const HRDashboard = lazy(() => import('./HRDashboard'))
const PayrollWorkspace = lazy(() => import('./HRWorkspaces').then(module => ({ default: module.PayrollWorkspace })))
const PayrollAffectorWorkspace = lazy(() => import('./HRWorkspaces').then(module => ({ default: module.PayrollAffectorWorkspace })))
const SalaryAdvanceWorkspace = lazy(() => import('./HRWorkspaces').then(module => ({ default: module.SalaryAdvanceWorkspace })))
const LeaveWorkspace = lazy(() => import('./HRWorkspaces').then(module => ({ default: module.LeaveWorkspace })))
const LeaveCalendarWorkspace = lazy(() => import('./HRWorkspaces').then(module => ({ default: module.LeaveCalendarWorkspace })))
const HRDocumentsWorkspace = lazy(() => import('./HRWorkspaces').then(module => ({ default: module.HRDocumentsWorkspace })))
const HRAttendanceWorkspace = lazy(() => import('./HRWorkspaces').then(module => ({ default: module.HRAttendanceWorkspace })))
const HRShiftsWorkspace = lazy(() => import('./HRWorkspaces').then(module => ({ default: module.HRShiftsWorkspace })))
const ProcurementWorkbench = lazy(() => import('./ProcurementWorkbench'))
const FinancialManagerLpoWorkspace = lazy(() => import('./FinancialManagerLpoWorkspace'))
const ReceivingClerkWorkspaceV2 = lazy(() => import('./ReceivingClerkWorkspaceV2'))
const FinanceWorkbench = lazy(() => import('./FinanceWorkbench'))
const InventoryWorkbench = lazy(() => import('./InventoryWorkbench'))
const DepartmentSupplyWorkspace = lazy(() => import('./DepartmentSupplyWorkspace'))
const StockOnHand = lazy(() => import('./StockOnHand'))
const StoreInventory = lazy(() => import('./StoreInventory'))
const MonthEndStocktake = lazy(() => import('./MonthEndStocktake'))
const StoreAnalysis = lazy(() => import('./StoreAnalysis'))
const DepartmentRequisitions = lazy(() => import('./DepartmentRequisitions'))
const MarketLists = lazy(() => import('./MarketLists'))
const StorePurchaseRequests = lazy(() => import('./StorePurchaseRequests'))
const InventoryCatalogue = lazy(() => import('./InventoryCatalogue'))
const ArticleManagement = lazy(() => import('./ArticleManagement'))
const SecurityCentre = lazy(() => import('./SecurityCentre'))
const AuditLog = lazy(() => import('./AuditLog'))
const StockLedgerRegister = lazy(() => import('./StockLedgerRegister'))
const InventoryBatchRegister = lazy(() => import('./InventoryBatchRegister'))
const AccessManagement = lazy(() => import('./AccessManagement'))
const EmployeeAccessRequests = lazy(() => import('./EmployeeAccessRequests'))
const SupplierManagement = lazy(() => import('./SupplierManagement'))
const SupplierQuotationOptionOne = lazy(() => import('./SupplierQuotationOptionOne'))
const ReceptionWorkspace = lazy(() => import('./HospitalityWorkspaces').then(module => ({default: module.ReceptionWorkspace})))
const RoomManagementWorkspace = lazy(() => import('./RoomManagementWorkspace'))
const FrontOfficeWorkspace = lazy(() => import('./FrontOfficeWorkspace'))
const FolioControlWorkspace = lazy(() => import('./FolioControlWorkspace'))
const GuestServicesWorkspace = lazy(() => import('./GuestServicesWorkspace'))
const FrontOfficeExtension = lazy(() => import('./FrontOfficeExtension'))
const HousekeepingCentre = lazy(() => import('./HousekeepingCentre'))
const SupportingDepartment = lazy(() => import('./SupportingDepartment'))
const HotelNightAudit = lazy(() => import('./HotelNightAudit'))
const BarPosWorkspace = lazy(() => import('./HospitalityWorkspaces').then(module => ({default: module.BarPosWorkspace})))
const KitchenDisplayWorkspace = lazy(() => import('./HospitalityWorkspaces').then(module => ({default: module.KitchenDisplayWorkspace})))
const POSManagementWorkspace = lazy(() => import('./HospitalityWorkspaces').then(module => ({default: module.POSManagementWorkspace})))
const UnitManagement = lazy(() => import('./UnitManagement'))
const MaterialsControl = lazy(() => import('./MaterialsControl'))
const POSMenuManagement = lazy(() => import('./POSMenuManagement'))
const InternalRequestBuilder = lazy(() => import('./OutletWorkflow').then((module) => ({ default: module.InternalRequestBuilder })))
const IncomingPickup = lazy(() => import('./OutletWorkflow').then((module) => ({ default: module.IncomingPickup })))
const EnterpriseMenuEngineering = lazy(() => import('../features/enterprise/OperationsAdmin').then(m => ({ default: m.EnterpriseMenuEngineering })))
const GrnPostingConsole = lazy(() => import('./StorekeeperSprintOne').then((module) => ({ default: module.GrnPostingConsole })))
const TransferDispatchConsole = lazy(() => import('./StorekeeperSprintOne').then((module) => ({ default: module.TransferDispatchConsole })))

const EnterprisePurchasingWorkbench = lazy(() => import('../features/enterprise/ProcurementFinance').then(module => ({ default: module.EnterprisePurchasingWorkbench })))
const EnterpriseQuoteMatrix = lazy(() => import('../features/enterprise/ProcurementFinance').then(module => ({ default: module.EnterpriseQuoteMatrix })))
const EnterprisePurchaseRequisitionBuilder = lazy(() => import('../features/enterprise/ProcurementFinance').then(module => ({ default: module.EnterprisePurchaseRequisitionBuilder })))
const EnterprisePurchaseOrderDetail = lazy(() => import('../features/enterprise/ProcurementFinance').then(module => ({ default: module.EnterprisePurchaseOrderDetail })))
const EnterpriseBlindReceiving = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseBlindReceiving })))
const EnterpriseSupplierReturn = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseSupplierReturn })))
const SupplierReturnReporter = lazy(() => import('../features/enterprise/SupplierReturnRequests'))
const EnterpriseDepartmentReturn = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseDepartmentReturn })))
const EnterpriseInvoiceMatching = lazy(() => import('../features/enterprise/ProcurementFinance').then(module => ({ default: module.EnterpriseInvoiceMatching })))
const EnterpriseBudgetMatrix = lazy(() => import('../features/enterprise/ProcurementFinance').then(module => ({ default: module.EnterpriseBudgetMatrix })))
const EnterprisePeriodClose = lazy(() => import('../features/enterprise/ProcurementFinance').then(module => ({ default: module.EnterprisePeriodClose })))
const EnterpriseCostCenters = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseCostCenters })))
const EnterpriseAuthorisationRules = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseAuthorisationRules })))
const EnterpriseArticleMaster = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseArticleMaster })))
const EnterpriseStocktakeSheet = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseStocktakeSheet })))
const EnterpriseStocktakeVariance = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseStocktakeVariance })))
const EnterpriseRecipeDetail = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseRecipeDetail })))
const EnterprisePosReconciliation = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterprisePosReconciliation })))
const EnterpriseWasteLogger = lazy(() => import('../features/enterprise/OperationsAdmin').then(module => ({ default: module.EnterpriseWasteLogger })))
const EnterpriseApprovalInbox = lazy(() => import('../features/enterprise/ProcurementFinance').then(module => ({ default: module.EnterpriseApprovalInbox })))

const listRoutes = new Set([
  'items', 'locations', 'suppliers',
  'balances', 'ledgers', 'batches', 'requisitions', 'approvals', 'orders', 'grns',
  'reorderRules', 'storeRequisitions', 'stockIssues', 'storeReturns', 'inspections',
  'supplierReturns', 'employees', 'departments', 'supplierItems',
])

const departmentSupplyRoles = new Set([
  'department supervisor',
  'outlet supervisor',
  'supervisor',
  'department head',
  'cost controller',
  'store keeper',
])

export default function AppShell() {
  const brand=useProductBrand()
  const app = useApp()
  const workspaceRef = useRef<HTMLElement>(null)
  const role = String(app.user.role || '').trim().toLowerCase()
  const { route } = app

  const scrollScope=workspaceScope(getSessionGeneration(),app.user,app.currentBranch,route)
  useEffect(()=>{
    const workspace=workspaceRef.current
    if(!workspace)return
    workspace.focus({preventScroll:true})
    const root=document.scrollingElement
    const saved=readWorkspaceScroll(scrollScope)
    const frame=requestAnimationFrame(()=>{if(root)root.scrollTop=saved?.document||0;workspace.scrollTop=saved?.workspace||0})
    const remember=()=>writeWorkspaceScroll(scrollScope,{document:root?.scrollTop||0,workspace:workspace.scrollTop})
    document.addEventListener('scroll',remember,{passive:true});workspace.addEventListener('scroll',remember,{passive:true})
    return ()=>{cancelAnimationFrame(frame);document.removeEventListener('scroll',remember);workspace.removeEventListener('scroll',remember)}
  },[scrollScope])

  let content: ReactNode = null
  if (!app.apiCoreSyncedAt) content = <WorkspaceDataGate />
  else if (!canAccessRoute(app.user, route)) content = <section className="mc-access-denied" role="alert">
    <h2>Access restricted</h2><p>Your authenticated role does not permit this workspace.</p>
    <button onClick={() => app.navTo('dashboard','Overview')}>Back to dashboard</button>
  </section>
  else if (!workspaceAvailable(route,app.apiSnapshotMode)) content = <WorkspaceDataGate />
  else if (route === 'security-centre') content = <SecurityCentre />
  else if (route === 'dashboard') content = <Dashboard />
  else if (route === 'hr-dashboard') content = <HRDashboard />
  else if (route === 'hr-payroll') content = <PayrollWorkspace />
  else if (route === 'hr-affectors') content = <PayrollAffectorWorkspace />
  else if (route === 'hr-advances') content = <SalaryAdvanceWorkspace />
  else if (route === 'hr-leave') content = <LeaveWorkspace />
  else if (route === 'hr-calendar') content = <LeaveCalendarWorkspace />
  else if (route === 'hr-documents') content = <HRDocumentsWorkspace />
  else if (route === 'hr-attendance') content = <HRAttendanceWorkspace />
  else if (route === 'hr-shifts') content = <HRShiftsWorkspace />
  else if (route === 'front-desk-reservations') content = <ReceptionWorkspace />
  else if (route === 'front-desk-rooms') content = <RoomManagementWorkspace />
  else if (['front-office-booking-centre','front-office-billing-windows','front-office-day-close'].includes(route)) content = <FrontOfficeExtension route={route} />
  else if (route === 'front-office-folios' || route === 'front-office-cashier') content = <FolioControlWorkspace key={scrollScope} mode={route==='front-office-cashier'?'cashier':'folio'} />
  else if (route === 'front-office-guest-services') content = <GuestServicesWorkspace key={scrollScope} />
  else if (['front-office-dashboard', 'front-office-arrivals', 'front-office-inhouse', 'front-office-departures', 'front-office-assignments', 'front-office-housekeeping', 'front-office-guests', 'front-office-folios', 'front-office-cashier', 'front-office-night-audit', 'front-office-reports', 'front-office-config'].includes(route)) content = <FrontOfficeWorkspace section={route} />
  else if (route === 'bar-pos') content = <BarPosWorkspace />
  else if (route === 'kitchen-display') content = <KitchenDisplayWorkspace />
  else if (route === 'pos-operations-management') content = <POSManagementWorkspace />
  else if (route === 'retail-checkout-preview') content = <RetailCheckoutPreview />
  else if (route === 'retail-catalogue') content = <RetailCatalogue />
  else if (route === 'retail-barcodes') content = <RetailBarcodeCentre />
  else if (route === 'retail-checkout') content = <RetailCheckout />
  else if (route === 'retail-returns') content = <RetailReturns />
  else if (route === 'retail-performance') content = <RetailPerformance />
  else if (route === 'retail-devices') content = <RetailDevices />
  else if (route === 'purchasing-workbench') content = <EnterprisePurchasingWorkbench />
  else if (route === 'purchasing-quotes') content = <EnterpriseQuoteMatrix />
  else if (route === 'purchasing-pr-new') content = <EnterprisePurchaseRequisitionBuilder />
  else if (route === 'purchasing-order-detail') content = <EnterprisePurchaseOrderDetail />
  else if (route === 'receiving-po-detail') content = <EnterpriseBlindReceiving />
  else if (route === 'receiving-return-new') content = <EnterpriseSupplierReturn />
  else if (route === 'supplier-return-report') content = <SupplierReturnReporter />
  else if (route === 'department-returns-new') content = <EnterpriseDepartmentReturn />
  else if (route === 'finance-invoice-matching') content = <EnterpriseInvoiceMatching />
  else if (route === 'finance-budgets') content = <EnterpriseBudgetMatrix />
  else if (route === 'finance-period-close') content = <EnterprisePeriodClose />
  else if (route === 'admin-cost-centers') content = <EnterpriseCostCenters />
  else if (route === 'admin-authorisation-rules') content = <EnterpriseAuthorisationRules />
  else if (route === 'admin-articles') content = <EnterpriseArticleMaster />
  else if (route === 'stocktake-sheet') content = <EnterpriseStocktakeSheet />
  else if (route === 'stocktake-variance') content = <EnterpriseStocktakeVariance />
  else if (route === 'month-end-stocktake') content = <MonthEndStocktake />
  else if (route === 'recipes-detail') content = <EnterpriseRecipeDetail />
  else if (route === 'pos-reconciliation') content = <EnterprisePosReconciliation />
  else if (route === 'waste-new') content = <EnterpriseWasteLogger />
  else if (route === 'approval-inbox') content = <EnterpriseApprovalInbox />
  else if (route === 'workflow-procure') content = role === 'financial manager'
    ? <FinancialManagerLpoWorkspace />
    : role === 'receiving clerk'
      ? <ReceivingClerkWorkspaceV2 />
      : <ProcurementWorkbench />
  else if (route === 'workflow-stores') content = role === 'department head'
    ? <DepartmentRequisitions />
    : departmentSupplyRoles.has(role)
      ? <DepartmentSupplyWorkspace />
      : <InventoryWorkbench />
  else if (route === 'market-lists') content = <MarketLists />
  else if (route === 'stock-on-hand') content = <StockOnHand />
  else if (route === 'store-transfers') content = <InventoryWorkbench initialTab="transfers" />
  else if (route === 'store-inventory') content = <StoreInventory />
  else if (route === 'store-analysis') content = <StoreAnalysis />
  else if (route === 'store-usage') content = <StoreAnalysis focus="usage" />
  else if (route === 'store-purchase-requests') content = <StorePurchaseRequests />
  else if (route === 'workflow-consume') content = <InventoryWorkbench initialTab="consumption" />
  else if (route === 'categories') content = <InventoryCatalogue />
  else if (route === 'items') content = <ArticleManagement />
  else if (route === 'uoms' || route === 'itemUnits') content = <UnitManagement />
  else if (route === 'workflow-pay') content = <FinanceWorkbench />
  else if (route === 'grn-posting') content = <GrnPostingConsole />
  else if (route === 'transfer-dispatch') content = <TransferDispatchConsole />
  else if (route === 'new-store-request') content = <InternalRequestBuilder />
  else if (route === 'incoming-pickup') content = <IncomingPickup />
  else if (route === 'usage-groups') content = <MaterialsControl section="usageGroups" />
  else if (route === 'waste-control') content = <MaterialsControl section="waste" />
  else if (route === 'recipes-production') content = <MaterialsControl section="recipes" />
  else if (route === 'pos-control') content = <MaterialsControl section="pos" />
  else if (route === 'pos-menu-management') content = <POSMenuManagement />
  else if (route === 'finance-governance') content = <MaterialsControl section="governance" />
  else if (route === 'integration-control') content = <MaterialsControl section="integrations" />
  else if (route === 'workflow-configure') content = <WorkflowHub kind="configure" />
  else if (route === 'suppliers') content = <SupplierManagement />
  else if (route === 'supplierItems') content = <SupplierQuotationOptionOne />
  else if (route==='employees'&&(app.user.isSuperuser||['hr manager','system administrator'].includes(role))) content = <EmployeeDirectory />
  else if (route === 'ledgers') content = <StockLedgerRegister />
  else if (route === 'batches') content = <InventoryBatchRegister />
  else if (listRoutes.has(route)) content = <ListView />
  else if (route === 'detail') content = <DetailView />
  else if (route === 'maintenance-centre') content = <SupportingDepartment key="maintenance" module="maintenance" />
  else if (route === 'laundry-centre') content = <SupportingDepartment key="laundry" module="laundry" />
  else if (route === 'minibar-centre') content = <SupportingDepartment key="minibar" module="minibar" />
  else if (route === 'events-centre') content = <SupportingDepartment key="events" module="events" />
  else if (route === 'recreation-centre') content = <SupportingDepartment key="recreation" module="recreation" />
  else if (route === 'lost-property-centre') content = <SupportingDepartment key="lost-property" module="lost-property" />
  else if (route === 'housekeeping-centre') content = <HousekeepingCentre />
  else if (route === 'hotel-night-audit') content = <HotelNightAudit />
  else if (route === 'accommodation-billing') content = <AccommodationBilling />
  else if (route === 'membership-centre') content = <MembershipCentre />
  else if (route === 'delivery-centre') content = <DeliveryCentre />
  else if (route === 'pos-report-centre') content = <POSReportCentre />
  else if (route === 'electronic-clearing') content = <ElectronicClearing />
  else if (route === 'account-mapping') content = <AccountMapping />
  else if (route === 'chart-centre') content = <ChartCentre />
  else if (route === 'financial-reports') content = <FinancialReports />
  else if (route === 'procurement-intelligence') content = <ProcurementIntelligenceCentre />
  else if (route === 'reports') content = <Reports />
  else if (route === 'menu-engineering') content = <EnterpriseMenuEngineering />
  else if (route === 'reportview') content = <ReportView />
  else if (route === 'hotel-profile') content = <HotelProfile />
  else if (route === 'audit-log') content = <AuditLog />
  else if (route === 'access-management') content = <AccessManagement />
  else if (route === 'employee-access-requests') content = <EmployeeAccessRequests />
  else content = <Dashboard />

  return <DocumentDrawerProvider><div className="neo-app-shell" data-ui-design={retailWorkspaceTheme(app.user,route) ? "retail-evergreen" : "hospitality-evergreen"}>
    <a className="neo-skip-link" href="#main-workspace">Skip to main workspace</a>
    <Sidebar />
    <div className="neo-app-main">
      <Header />
      <ConnectionNotice />
      <main ref={workspaceRef} id="main-workspace" tabIndex={-1} className={`neo-workspace route-${route}`} data-route={route} data-snapshot-mode={app.apiSnapshotMode}>
        <EnterpriseDocumentHotspots>
          <WorkspaceErrorBoundary key={scrollScope} onHome={() => { const home=app.activeModule==='hr'&&canAccessRoute(app.user,'hr-dashboard')?{route:'hr-dashboard',crumb:'Human resources'}:operationsLandingFor(app.user); if(canAccessRoute(app.user,home.route))app.navTo(home.route,home.crumb) }}>
            <Suspense fallback={<RouteSkeleton key={scrollScope} />}>{content}</Suspense>
          </WorkspaceErrorBoundary>
        </EnterpriseDocumentHotspots>
      </main>
      <footer className="hotel-system-footer">{brand.footer}</footer>
    </div>
  </div></DocumentDrawerProvider>
}

function WorkspaceDataGate(){
 const app=useApp()
 const loading=app.apiRefreshing||app.apiStatus==='loading'||app.apiStatus==='idle'
 return <section className="neo-data-state" role="status">
   <h2>{loading?'Verifying workspace records':app.apiCoreSyncedAt?'Workspace data unavailable':'Connection could not be verified'}</h2>
   <p>{loading?'Retrieving the required authorized records.':app.apiCoreSyncedAt?'This workspace requires a complete shared snapshot. Other authorized workspaces with independent data can still be opened.':'Verify the server connection before accessing operational records.'}</p>
   {!loading&&app.apiMessage&&<p style={{whiteSpace:'pre-line',overflowWrap:'anywhere'}}>{app.apiMessage}</p>}
   <button type="button" disabled={loading} onClick={()=>void app.refreshData()}>Retry workspace</button>
 </section>
}

function RouteSkeleton() {
  const [delayed,setDelayed]=useState(false)
  useEffect(()=>{
    const timer=window.setTimeout(()=>setDelayed(true),8000)
    return ()=>window.clearTimeout(timer)
  },[])
  if(delayed)return <section className="neo-screen-failure" role="status" aria-live="polite">
    <h2>Workspace is taking longer than expected</h2>
    <p>It may be a slow connection or an application update. Reload to fetch the latest screen, or choose another workspace. Reloading discards unsaved form entries.</p>
    <div className="neo-screen-failure-actions"><button type="button" onClick={()=>window.location.reload()}>Reload application</button></div>
  </section>
  return <div className="neo-route-skeleton" role="status" aria-live="polite" aria-label="Loading workspace">
    <p className="neo-route-loading-label">Loading workspace…</p>
    <div className="neo-skeleton-line is-title" />
    <div className="neo-skeleton-kpis">{[0, 1, 2, 3].map((item) => <div key={item} />)}</div>
    <div className="neo-skeleton-panel" />
  </div>
}
