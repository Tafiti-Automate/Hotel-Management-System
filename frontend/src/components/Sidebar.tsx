import {useProductBrand} from '../state/ProductBrandContext'
import { useEffect, useState } from 'react'
import './sidebar-navigation.css'
import { useApp } from '../state/AppContext'
import { Icon } from './Icon'
import { retailWorkspaceTheme } from '../lib/industryModules'
import { Avatar } from './Avatar'
import { canAccessRoute, canSwitchBranches, canSwitchModules, operationsLandingFor, roleKey } from '../lib/access'
import { prepareRoleNavigation, searchRoleNavigation, type NavGroup } from '../features/shared/roleNavigation'

const roleNavigation: Record<string, NavGroup[]> = {
  receptionist: [{ heading: 'Front office', items: [{ route: 'front-desk-reservations', label: 'Reservations desk', icon: 'hotel' }] }],
  'reservations agent': [{ heading: 'Reservations', items: [{ route: 'front-desk-reservations', label: 'Room availability & bookings', icon: 'event_available' }] }],
  'front office manager': [{ heading: 'Front Office', items: [
    { route: 'front-office-dashboard', label: 'Front Office Dashboard', icon: 'space_dashboard' },
    { route: 'front-desk-rooms', label: 'Room Management', icon: 'hotel' },
    { route: 'front-desk-reservations', label: 'Reservation Management', icon: 'event_available' },
  ] },{ heading: 'Guest stay', items: [
    { route: 'front-office-arrivals', label: 'Arrivals & Check-in', icon: 'login' },
    { route: 'front-office-inhouse', label: 'In-house Guests', icon: 'groups' },
    { route: 'front-office-departures', label: 'Departures & Check-out', icon: 'logout' },
    { route: 'front-office-assignments', label: 'Room Assignments & Moves', icon: 'swap_horiz' },
    { route: 'front-office-housekeeping', label: 'Housekeeping Status', icon: 'cleaning_services' },
    { route: 'front-office-guests', label: 'Guest Profiles', icon: 'person' },
  ] },{ heading: 'Front Office controls', items: [
    { route: 'front-office-folios', label: 'Guest Folios & Billing', icon: 'receipt_long' },
    { route: 'front-office-cashier', label: 'Cashier & Shift Reconciliation', icon: 'payments' },
    { route: 'front-office-night-audit', label: 'Night Audit Review', icon: 'history' },
    { route: 'front-office-reports', label: 'Front Office Reports', icon: 'bar_chart' },
    { route: 'front-office-config', label: 'Front Office Configuration', icon: 'settings' },
  ] }],
  chef: [{ heading: 'Kitchen', items: [{ route:'kitchen-display', label:'Kitchen queue', icon:'restaurant' }] }],
  'f&b manager': [{ heading: 'Food & beverage', items: [{ route:'pos-operations-management', label:'Restaurant & bar', icon:'restaurant_menu' }] }],
  housekeeper: [{ heading:'Housekeeping', items:[{route:'housekeeping-centre',label:'My cleaning assignments',icon:'cleaning_services'}] }],
  'housekeeping supervisor': [{ heading:'Housekeeping',items:[{route:'housekeeping-centre',label:'Housekeeping Management',icon:'cleaning_services'}] }],
  'engineering supervisor': [{ heading:'Engineering',items:[{route:'maintenance-centre',label:'Maintenance tasks',icon:'build'}] }],
  'laundry supervisor': [{ heading:'Laundry',items:[{route:'laundry-centre',label:'Laundry & linen',icon:'local_laundry_service'}] }],
  'minibar supervisor': [{ heading:'Minibar',items:[{route:'minibar-centre',label:'Minibar management',icon:'local_bar'}] }],
  'banquet & events supervisor': [{ heading:'Events',items:[{route:'events-centre',label:'Conference & events',icon:'event'}] }],
  'recreation supervisor': [{ heading:'Recreation',items:[{route:'recreation-centre',label:'Recreation & wellness',icon:'pool'}] }],
  bartender: [{ heading: 'Bar', items: [{ route: 'bar-pos', label: 'Open bar checks', icon: 'point_of_sale' }] }],
  waiter: [{ heading: 'Restaurant', items: [{ route: 'bar-pos', label: 'Restaurant checks', icon: 'restaurant' }] }],
  cashier: [{ heading: 'Cashier', items: [{ route: 'bar-pos', label: 'POS check register', icon: 'receipt_long' }] }],
  'bar supervisor': [{ heading: 'Bar supervision', items: [{ route: 'bar-pos', label: 'Bar check register', icon: 'point_of_sale' },{route:'pos-operations-management',label:'Tables & restaurant bookings',icon:'restaurant_menu'}] }],
  'department supervisor': [
    { heading: 'Department', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'new-store-request', label: 'New store request', icon: 'add_circle' },
      { route: 'workflow-stores', label: 'My requests', icon: 'assignment' },
      { route: 'incoming-pickup', label: 'Confirm pickup', icon: 'fact_check' },
      { route: 'waste-new', label: 'Record waste', icon: 'delete_sweep' },
    ] },
  ],
  supervisor: [
    { heading: 'Department', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'new-store-request', label: 'New store request', icon: 'add_circle' },
      { route: 'workflow-stores', label: 'My requests', icon: 'assignment' },
      { route: 'incoming-pickup', label: 'Confirm pickup', icon: 'fact_check' },
      { route: 'waste-new', label: 'Record waste', icon: 'delete_sweep' },
    ] },
  ],
  'department head': [
    { heading: 'Department', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'workflow-stores', label: 'Department request approvals', icon: 'approval' },
      { route: 'waste-control', label: 'Waste review', icon: 'delete_sweep' },
      { route: 'purchasing-pr-new', label: 'New purchase requisition', icon: 'add_shopping_cart' },
      { route: 'market-lists', label: 'Daily Market Lists', icon: 'restaurant' },
      { route: 'recipes-production', label: 'Recipe costing', icon: 'menu_book' },
    ] },
    { heading: 'Insights', items: [{ route: 'reports', label: 'Reports', icon: 'bar_chart' }] },
  ],
  'store keeper': [
    { heading: 'Daily store work', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'transfer-dispatch', label: 'Transfer fulfillment', icon: 'local_shipping' },
      { route: 'workflow-stores', label: 'Issue requests', icon: 'inventory' },
      { route: 'store-transfers', label: 'Transfers', icon: 'sync_alt' },
      { route: 'department-returns-new', label: 'Department returns', icon: 'assignment_return' },
      { route: 'supplier-return-report', label: 'Report goods for supplier return', icon: 'report_problem' },
    ] },
    { heading:'Inventory & shortages',items:[
      { route: 'stock-on-hand', label: 'Stock on Hand Control', icon: 'inventory' },
      { route: 'batches', label: 'Batches & expiry', icon: 'inventory_2' },
      { route: 'locations', label: 'Stores & locations', icon: 'warehouse' },
      { route: 'store-purchase-requests', label: 'Purchase requests', icon: 'shopping_cart' },
    ] },
  ],
  'cost controller': [
    { heading: 'Control desk', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'stock-on-hand', label: 'Stock on Hand', icon: 'inventory' },
      { route: 'batches', label: 'Batches & expiry', icon: 'inventory_2' },
      { route: 'workflow-stores', label: 'Request control', icon: 'fact_check' },
      { route: 'waste-control', label: 'Waste audit', icon: 'delete_sweep' },
      { route: 'receiving-return-new', label: 'Return to supplier', icon: 'assignment_return' },
    ] },
    { heading:'Food & beverage control',items:[
      { route: 'recipes-production', label: 'Recipe costing', icon: 'menu_book' },
      { route: 'pos-menu-management', label: 'Points of Sale Management', icon: 'restaurant_menu' },
      { route: 'pos-reconciliation', label: 'POS reconciliation', icon: 'point_of_sale' },
      { route: 'menu-engineering', label: 'Menu sales analysis', icon: 'scatter_plot' },
    ] },
    { heading:'Stocktaking & reconciliation',items:[
      { route: 'store-inventory', label: 'Manage inventory', icon: 'inventory_2' },
      { route: 'stocktake-sheet', label: 'Physical stocktake', icon: 'checklist' },
      { route: 'stocktake-variance', label: 'Stocktake variances', icon: 'difference' },
      { route: 'month-end-stocktake', label: 'Month-end stocktake', icon: 'calendar_month' },
    ] },
    { heading: 'Master data', items: [
      { route: 'suppliers', label: 'Suppliers', icon: 'local_shipping' },
      { route: 'purchasing-quotes', label: 'Supplier quote approvals', icon: 'request_quote' },
      { route: 'supplierItems', label: 'Supplier prices', icon: 'receipt_long' },
      { route: 'locations', label: 'Stores management', icon: 'warehouse' },
      { route: 'departments', label: 'Departments management', icon: 'account_tree' },
      { route: 'categories', label: 'Major & Item Groups', icon: 'category' },
      { route: 'usage-groups', label: 'Usage Groups', icon: 'layers' },
      { route: 'items', label: 'Articles', icon: 'category' },
      { route: 'uoms', label: 'Units & conversions', icon: 'straighten' },
    ] },
    { heading: 'Insights', items: [{ route: 'store-usage', label: 'Usage', icon: 'monitoring' }, { route: 'store-analysis', label: 'Stock analysis', icon: 'bar_chart' }, { route: 'procurement-intelligence', label: 'Procurement Intelligence Centre', icon:'monitoring' }, { route: 'reports', label: 'All reports', icon: 'bar_chart' }] },
  ],
  'procurement manager': [
    { heading: 'Procurement', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'purchasing-workbench', label: 'PR-to-PO workbench', icon: 'shopping_cart' },
      { route: 'purchasing-quotes', label: 'Supplier quotes', icon: 'request_quote' },
      { route: 'workflow-procure', label: 'Procurement workflow', icon: 'account_tree' },
    ] },
    { heading: 'Insights', items: [{ route: 'procurement-intelligence', label: 'Procurement Intelligence Centre', icon: 'monitoring' }, { route: 'reports', label: 'Reports', icon: 'bar_chart' }] },
  ],
  'procurement officer': [
    { heading: 'Procurement', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'purchasing-workbench', label: 'PR-to-PO workbench', icon: 'shopping_cart' },
      { route: 'purchasing-quotes', label: 'Supplier quotes', icon: 'request_quote' },
      { route: 'workflow-procure', label: 'Procurement workflow', icon: 'account_tree' },
    ] },
    { heading: 'Insights', items: [{ route: 'reports', label: 'Reports', icon: 'bar_chart' }] },
  ],
  'financial manager': [
    { heading: 'Approvals', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'approval-inbox', label: 'Approval inbox', icon: 'approval' },
      { route: 'workflow-procure', label: 'LPO workbench', icon: 'receipt_long' },
      { route: 'workflow-pay', label: 'Invoices & payments', icon: 'payments' },
      { route: 'finance-invoice-matching', label: '3-way invoice matching', icon: 'fact_check' },
      { route: 'hr-payroll', label: 'Payroll approval', icon: 'account_balance_wallet' },
    ] },
    { heading:'Budgets & period close',items:[
      { route: 'finance-budgets', label: 'Monthly budgets', icon: 'table_chart' },
      { route: 'month-end-stocktake', label: 'Month-end inventory approval', icon: 'calendar_month' },
      { route: 'finance-period-close', label: 'Month-end close', icon: 'lock' },
      { route: 'finance-governance', label: 'Finance governance', icon: 'account_balance' },
    ] },
    { heading: 'Insights', items: [{ route: 'reports', label: 'Reports', icon: 'bar_chart' }] },
  ],
  'accounts payable clerk': [
    { heading: 'Accounts payable', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'finance-invoice-matching', label: '3-way invoice matching', icon: 'fact_check' },
      { route: 'workflow-pay', label: 'Invoices & payments', icon: 'payments' },
    ] },
    { heading: 'Control evidence', items: [{ route: 'reports', label: 'Reports', icon: 'bar_chart' }] },
  ],
  'general manager': [
    { heading: 'Management', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'menu-engineering', label: 'Menu engineering', icon: 'scatter_plot' },
      { route: 'approval-inbox', label: 'Final approvals', icon: 'verified' },
      { route: 'workflow-pay', label: 'Release supplier payments', icon: 'payments' },
    ] },
    { heading: 'Insights', items: [{ route: 'reports', label: 'Reports', icon: 'bar_chart' }] },
  ],
  'receiving clerk': [
    { heading: 'Receiving', items: [
      { route: 'dashboard', label: 'Overview', icon: 'space_dashboard' },
      { route: 'workflow-procure', label: 'Receiving & GRN', icon: 'local_shipping' },
      { route: 'receiving-po-detail', label: 'Blind receiving', icon: 'inventory' },
      { route: 'supplier-return-report', label: 'Report rejected goods', icon: 'report_problem' },
    ] },
    { heading: 'Insights', items: [{ route: 'reports', label: 'Reports', icon: 'bar_chart' }] },
  ],
}

// Legacy outlet title resolves to the same narrow operational menu.
roleNavigation['outlet supervisor'] = roleNavigation['department supervisor']

const adminNavigation: NavGroup[] = [
  { heading: 'Master data', items: [
    { route:'dashboard', label:'IT dashboard', icon:'space_dashboard' },
    { route:'admin-cost-centers', label:'Cost center / Stores', icon:'warehouse' },
    { route: 'front-desk-rooms', label: 'Rooms & room types', icon: 'hotel' },
    { route:'admin-articles', label:'Article master', icon:'inventory_2' },
    { route:'admin-authorisation-rules', label:'Authorisation rules', icon:'rule' },
    { route:'uoms', label:'Unit conversions', icon:'straighten' },
    { route:'categories', label:'Item super groups', icon:'category' },
  ] },
  { heading: 'System controls', items: [
    { route:'security-centre', label:'Security Centre', icon:'shield' },
    { route:'access-management', label:'Users / Roles', icon:'manage_accounts' },
    { route:'employee-access-requests', label:'Employee access requests', icon:'verified_user' },
    { route:'audit-log', label:'Immutable audit', icon:'history' },
    { route:'integration-control', label:'Integrations', icon:'hub' },
    { route:'hotel-profile', label:'Property setup', icon:'settings' },
  ] },
]

const hrNavigation: NavGroup[] = [
  { heading: 'Human resources', items: [
    { route: 'hr-dashboard', label: 'People overview', icon: 'groups' },
    { route: 'employees', label: 'Employee management', icon: 'badge' },
    { route: 'employee-access-requests', label: 'Access requests', icon: 'verified_user' },
    { route: 'departments', label: 'Departments', icon: 'account_tree' },
  ] },
  { heading: 'Payroll', items: [
    { route: 'hr-payroll', label: 'Payroll management', icon: 'payments' },
    { route: 'hr-affectors', label: 'Payroll affectors', icon: 'tune' },
    { route: 'hr-advances', label: 'Salary advances', icon: 'account_balance_wallet' },
  ] },
  { heading: 'Attendance & shifts', items: [
    { route: 'hr-attendance', label: 'Daily attendance', icon: 'fact_check' },
    { route: 'hr-shifts', label: 'Shift templates', icon: 'schedule' },
  ] },
  { heading: 'Leave & records', items: [
    { route: 'hr-leave', label: 'Leave management', icon: 'event_available' },
    { route: 'hr-calendar', label: 'Leave calendar', icon: 'calendar_month' },
    { route: 'hr-documents', label: 'Documents', icon: 'folder_open' },
  ] },
  { heading: 'Administration', items: [
    { route: 'access-management', label: 'User access', icon: 'manage_accounts' },
  ] },
]

export function getPermittedNavigation(app:Pick<ReturnType<typeof useApp>,'user'|'activeModule'>):NavGroup[]{
  const role = roleKey(app.user)
  // Front Office Manager always receives the dedicated operational sidebar.
  // The HR module switch must never replace the PMS navigation for this role.
  const rawGroups = role === 'front office manager'
    ? roleNavigation[role]
    : app.activeModule === 'hr' ? hrNavigation : (roleNavigation[role] || adminNavigation)
  const financialGroups = app.activeModule !== 'hr' && canAccessRoute(app.user, 'financial-reports')
    ? [...rawGroups, { heading: 'Financial Reports', items: [{ route: 'financial-reports', label: 'Financial Reports', icon: 'assessment' }, { route: 'chart-centre', label: 'Chart of Accounts', icon: 'book_2' }, { route: 'account-mapping', label: 'Operational Account Mapping', icon: 'account_tree' }, { route: 'electronic-clearing', label: 'Electronic Clearing', icon: 'account_balance_wallet' }] }]
    : rawGroups
  const reportingGroups = app.activeModule !== 'hr' && canAccessRoute(app.user, 'pos-report-centre')
    ? [...financialGroups, { heading: 'POS Reports', items: [{ route: 'pos-report-centre', label: 'Point of Sale Reports', icon: 'assessment' }] }]
    : financialGroups
  const operationalGroups = app.activeModule !== 'hr' ? [...reportingGroups,{heading:'POS operations',items:[{route:'membership-centre',label:'Membership Centre',icon:'group'},{route:'delivery-centre',label:'Delivery Centre',icon:'local_shipping'}]}] : reportingGroups
  const billingGroups = app.activeModule !== 'hr' ? [...operationalGroups,{heading:'Front Office advanced',items:[{route:'front-office-booking-centre',label:'Reservations & Rates',icon:'event'},{route:'front-office-billing-windows',label:'Billing Windows',icon:'receipt_long'},{route:'front-office-folios',label:'Guest Folios & Statements',icon:'receipt_long'},{route:'front-office-cashier',label:'Cashier Reconciliation',icon:'payments'},{route:'front-office-day-close',label:'Night Audit Preparation',icon:'schedule'}]},{heading:'Hotel billing',items:[{route:'accommodation-billing',label:'Accommodation Billing',icon:'receipt_long'},{route:'hotel-night-audit',label:'Hotel Night Audit',icon:'schedule'}]}] : operationalGroups
  const hotelGroups = app.activeModule !== 'hr' ? [...billingGroups,{heading:'Guest services',items:[{route:'front-office-guest-services',label:'Guest Services Centre',icon:'support_agent'}]},{heading:'Hotel operations',items:[{route:'housekeeping-centre',label:'Housekeeping Management',icon:'cleaning_services'},{route:'maintenance-centre',label:'Engineering & Maintenance',icon:'build'},{route:'laundry-centre',label:'Laundry & Linen',icon:'local_laundry_service'},{route:'minibar-centre',label:'Minibar Management',icon:'local_bar'},{route:'events-centre',label:'Conference & Events',icon:'event'},{route:'recreation-centre',label:'Recreation & Wellness',icon:'pool'},{route:'lost-property-centre',label:'Lost & Found',icon:'lost_property'}]}] : billingGroups
  const retailGroups: NavGroup[] = [
    {heading:'Trading',items:[{route:'retail-checkout',label:'POS',icon:'point_of_sale'},{route:'retail-returns',label:'Returns & refunds',icon:'receipt_long'}]},
    {heading:'Retail management',items:[{route:'retail-performance',label:'Sales dashboard',icon:'analytics'},{route:'retail-catalogue',label:'Product catalogue',icon:'inventory_2'},{route:'retail-barcodes',label:'Barcode & labels',icon:'barcode'}]},
    {heading:'Counter support',items:[{route:'retail-devices',label:'POS diagnostics',icon:'devices'}]},
  ]
  const profileGroups = app.activeModule !== 'hr' && retailGroups.some(group=>group.items.some(item=>canAccessRoute(app.user,item.route)))
    ? [...retailGroups,...hotelGroups] : hotelGroups
  const homeRoute=app.activeModule==='hr'&&canAccessRoute(app.user,'hr-dashboard')?'hr-dashboard':operationsLandingFor(app.user).route
  return prepareRoleNavigation(profileGroups,homeRoute,route=>canAccessRoute(app.user,route))
}

export default function Sidebar() {
  const brand=useProductBrand()
  const app = useApp()
  const [desktopCollapsed, setCollapsed] = useState(false)
  const [narrow, setNarrow] = useState(false)
  const collapsed = desktopCollapsed && !narrow
  const [mobileOpen, setMobileOpen] = useState(false)
  const role = roleKey(app.user)
  const [menuQuery,setMenuQuery]=useState('')
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(() => new Set(['front office manager','financial manager','general manager'].includes(role)?['POS operations','Hotel operations','Front Office controls','Hotel billing']:[]))
  const administrator = app.user.isSuperuser || role === 'system administrator'
  const retailTheme = retailWorkspaceTheme(app.user, app.route)
  const permittedGroups=getPermittedNavigation(app)
  const query=menuQuery.trim()
  const groups=searchRoleNavigation(permittedGroups,query)
  const menuCount=permittedGroups.reduce((count,group)=>count+group.items.length,0)
  // When a workspace opens, keep the corresponding navigation group visible.
  useEffect(()=>{const active=permittedGroups.find(group=>group.items.some(item=>item.route===app.navActive));if(active)setCollapsedGroups(old=>{if(!old.has(active.heading))return old;const next=new Set(old);next.delete(active.heading);return next})},[app.navActive,role,app.activeModule])
  useEffect(()=>{setMenuQuery('');setCollapsedGroups(new Set(['front office manager','financial manager','general manager'].includes(role)?['POS operations','Hotel operations','Front Office controls','Hotel billing']:[]))},[app.user.id,app.user.branchId,role,app.activeModule])

  const branchLocked = !canSwitchBranches(app.user) && Boolean(app.user.branchId)
  const branchOptions = branchLocked
    ? app.data.branches.filter((branch) => String(branch.id) === app.user.branchId)
    : app.data.branches
  const locationName = role === 'store keeper' && app.data.locations.length === 1
    ? String(app.data.locations[0].name || '')
    : ''
  const contextName = locationName || app.user.departmentName || app.currentBranch || app.user.branchName || 'Current workspace'

  const toggleGroup = (heading: string) => {
    setCollapsedGroups((current) => {
      const next = new Set(current)
      if (next.has(heading)) next.delete(heading)
      else next.add(heading)
      return next
    })
  }

  useEffect(() => {
    const query=window.matchMedia('(max-width: 1040px)')
    const sync=()=>{setNarrow(query.matches);if(!query.matches)setMobileOpen(false)}
    sync();query.addEventListener('change',sync)
    return ()=>query.removeEventListener('change',sync)
  }, [])

  useEffect(() => {
    const open = () => setMobileOpen(true)
    window.addEventListener('tafiti-sidebar-open', open)
    return () => window.removeEventListener('tafiti-sidebar-open', open)
  }, [])

  useEffect(()=>{if(!mobileOpen)return;const close=(e:KeyboardEvent)=>{if(e.key==='Escape'){setMobileOpen(false);document.querySelector<HTMLButtonElement>('.neo-mobile-menu')?.focus()}};document.addEventListener('keydown',close);return()=>document.removeEventListener('keydown',close)},[mobileOpen])

  return <>
    {mobileOpen && <button className="neo-sidebar-backdrop" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}

    <aside inert={narrow&&!mobileOpen?true:undefined} aria-hidden={narrow&&!mobileOpen?true:undefined} className={`neo-sidebar ${collapsed ? 'is-collapsed' : ''} ${mobileOpen ? 'is-mobile-open' : ''}`}>
      <div className="neo-sidebar-brand">
        <span className="neo-brand-mark"><Icon name={brand.id==='i3'?'account_balance':'business_center'} size={21} color='#D8B46C' /></span>
        {!collapsed && <span className="neo-brand-copy"><strong>{brand.wordmark}</strong><small>{brand.id==='i3'?brand.description:retailTheme ? 'Retail management' : 'Business Management'}</small></span>}
        <button className="neo-icon-button neo-sidebar-collapse" onClick={() => setCollapsed((value) => !value)} aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'} title={collapsed ? 'Expand navigation' : 'Collapse navigation'} aria-expanded={!collapsed}>
          <Icon name={collapsed ? 'right_panel_open' : 'left_panel_close'} size={18} />
        </button>
        <button className="neo-icon-button neo-sidebar-mobile-close" onClick={() => setMobileOpen(false)} aria-label="Close navigation"><Icon name="close" size={19} /></button>
      </div>

      {!collapsed && <div className="neo-context-wrap">
        <button
          type="button"
          className="neo-context-card"
          onClick={administrator && !branchLocked ? app.toggleBranch : undefined}
          aria-expanded={administrator && !branchLocked ? app.branchOpen : undefined}
          aria-haspopup={administrator && !branchLocked ? 'listbox' : undefined}
          disabled={!administrator || branchLocked}
        >
          <span className="neo-context-icon"><Icon name={role === 'store keeper' ? 'warehouse' : app.activeModule === 'hr' ? 'groups' : 'business'} size={17} /></span>
          <span className="neo-context-copy"><small>{role === 'store keeper' ? 'Store / property' : app.user.departmentName ? 'Department' : retailTheme ? 'Outlet' : 'Property'}</small><strong>{contextName}</strong></span>
          {administrator && !branchLocked && <Icon name="expand_more" size={16} />}
        </button>
        {app.branchOpen && <>
          <button className="neo-popover-backdrop" aria-label="Close property selector" onClick={app.closePop} />
          <div className="neo-branch-menu">
            {branchOptions.map((branch) => <button key={String(branch.id)} onClick={() => app.selectBranch(String(branch.name))}>{String(branch.name)}</button>)}
            {!branchOptions.length && <span>No properties available</span>}
          </div>
        </>}
      </div>}

      {!collapsed&&menuCount>=8&&<div className="neo-nav-search"><label className="neo-nav-search-field"><Icon name="search" size={16}/><input type="search" aria-label="Find a menu" placeholder="Find a menu…" value={menuQuery} onChange={e=>setMenuQuery(e.target.value)}/></label>{query&&<button type="button" className="neo-nav-search-clear" aria-label="Clear menu search" onClick={()=>setMenuQuery('')}><Icon name="close" size={15}/></button>}</div>}
      <nav className="neo-sidebar-nav" aria-label="Primary navigation">
        {query&&groups.length===0&&<p className="neo-nav-empty" role="status">No matching permitted menus.</p>}
        {!query&&!groups.length&&<p className="neo-nav-empty" role="status">No work areas are assigned here. Ask your administrator to review your access.</p>}
        {groups.map((group) => {
          const groupId = `navigation-${group.heading.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`
          const groupCollapsed = group.heading!=='Start here' && !query&&collapsedGroups.has(group.heading)
          return <section className={`neo-nav-group ${groupCollapsed ? 'is-collapsed' : ''}`} key={group.heading} aria-labelledby={!collapsed?`${groupId}-label`:undefined}>
            {!collapsed && group.heading==='Start here' && <div className="neo-nav-heading axis-start-heading" id={`${groupId}-label`}><span>Start here</span></div>}
            {!collapsed && group.heading!=='Start here' && <button
              id={`${groupId}-label`}
              type="button"
              className="neo-nav-heading"
              onClick={() => toggleGroup(group.heading)}
              aria-expanded={!groupCollapsed}
              aria-controls={groupId}
            >
              <span>{group.heading}</span>
              <Icon name={groupCollapsed ? 'chevron_right' : 'expand_more'} size={15} />
            </button>}
            <div className="neo-nav-items" id={groupId} hidden={!collapsed && groupCollapsed}>
              {group.items.map((item) => {
                const active = app.navActive === item.route || (item.route === 'uoms' && app.navActive === 'itemUnits')
                return <button
                  type="button"
                  key={item.route}
                  data-route={item.route}
                  className={`neo-nav-item ${active ? 'is-active' : ''}`}
                  aria-current={active ? 'page' : undefined}
                  aria-label={item.label}
                  title={collapsed ? item.label : undefined}
                  onClick={() => {
                    app.navTo(item.route, item.label)
                    setMenuQuery('')
                    setMobileOpen(false)
                  }}
                >
                  <span className="neo-nav-icon"><Icon name={item.icon || 'chevron_right'} size={20} /></span>
                  {!collapsed && <span>{item.label}</span>}
                  {!collapsed && active && <i aria-hidden="true" />}
                </button>
              })}
            </div>
          </section>
        })}
      </nav>

      <div className="neo-sidebar-footer">
        {canSwitchModules(app.user) && <button type="button" className="neo-module-switch" onClick={app.gotoModules} title="Switch workspace">
          <Icon name="apps" size={18} />
          {!collapsed && <span>Switch workspace</span>}
        </button>}

        <div className={`neo-sidebar-user ${collapsed ? 'is-compact' : ''}`}>
          <Avatar src={app.user.photoUrl} name={app.user.name} size={34} radius={10} />
          {!collapsed && <span className="neo-sidebar-user-copy"><strong>{app.user.name}</strong><small>{app.user.role}</small></span>}
          {!collapsed && <button className="neo-icon-button" onClick={app.logout} aria-label="Sign out" title="Sign out"><Icon name="logout" size={17} /></button>}
        </div>
      </div>
    </aside>
  </>
}
