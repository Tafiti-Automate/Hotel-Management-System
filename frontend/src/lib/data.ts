// Entity configuration and report definitions for the stock-management UI.

export type Row = Record<string, any>

export type EntityKey =
  | 'items' | 'categories' | 'uoms' | 'itemUnits' | 'locations' | 'suppliers'
  | 'supplierItems'
  | 'departments' | 'employees' | 'branches'
  | 'balances' | 'ledgers' | 'batches'
  | 'reorderRules' | 'storeRequisitions' | 'stockIssues' | 'storeReturns'
  | 'requisitions' | 'orders' | 'grns' | 'inspections' | 'supplierReturns'

export interface Line { item: string; qty: number; uom: string; unitCost: number }

export interface ColumnDef {
  key: string
  label: string
  w: string
  kind: 'bold' | 'mono' | 'text' | 'num' | 'money' | 'money2' | 'status' | 'rating'
  align?: 'right'
}

export interface FieldDef {
  key: string
  label: string
  type: 'text' | 'password' | 'number' | 'select' | 'date' | 'textarea'
  opts?: string
  hint?: string
  placeholder?: string
}

export interface EntityConfig {
  title: string
  sub: string
  icon: string
  add?: string
  singular?: string
  prefix?: string
  editable?: boolean
  detail?: boolean
  cols: ColumnDef[]
  fields?: FieldDef[]
}

export interface ReportCard {
  id: string
  title: string
  desc: string
  icon: string
  grp: string
  source: 'backend' | 'local'
  controlledDocument?: 'lpo' | 'grn'
}

export const cfg: Record<string, EntityConfig> = {
  items: {
    title: 'Items', sub: 'All stock items across stores', icon: 'inventory_2', add: 'Add item', singular: 'Item', prefix: 'ITM-', editable: true,
    cols: [
      { key: 'name', label: 'Item', w: 'minmax(0,1.7fr)', kind: 'bold' },
      { key: 'sku', label: 'SKU', w: '1fr', kind: 'mono' },
      { key: 'categoryPath', label: 'Major / item group', w: '1.35fr', kind: 'text' },
      { key: 'businessType', label: 'Type', w: '1.15fr', kind: 'status' },
      { key: 'vatLabel', label: 'Purchase VAT', w: '1fr', kind: 'text' },
      { key: 'store', label: 'Store', w: '1.1fr', kind: 'text' },
      { key: 'onHand', label: 'On hand', w: '90px', kind: 'num', align: 'right' },
      { key: 'reorder', label: 'Reorder', w: '90px', kind: 'num', align: 'right' },
      { key: 'unitCost', label: 'Unit cost', w: '100px', kind: 'money2', align: 'right' },
      { key: 'status', label: 'Status', w: '104px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'name', label: 'Item name', type: 'text' },
      { key: 'sku', label: 'SKU', type: 'text', placeholder: 'Generated after saving', hint: 'Generated automatically' },
      { key: 'majorGroup', label: 'Major group', type: 'select', opts: 'majorGroups', hint: 'Select the top-level inventory family first.' },
      { key: 'category', label: 'Item group', type: 'select', opts: 'itemGroups', hint: 'Only groups inside the selected Major Group are shown.' },
      { key: 'businessType', label: 'Business classification', type: 'select', opts: 'businessTypes' },
      { key: 'taxTreatment', label: 'Purchase VAT treatment *', type: 'select', opts: 'vatTreatments', hint: 'Choose VAT applicable (18%) or No VAT (0%). This controls VAT on future LPO lines, not the Article category.' },
      { key: 'uom', label: 'Base stock unit', type: 'select', opts: 'uoms' },
      { key: 'reorder', label: 'Reorder level', type: 'number' },
      { key: 'batchTracking', label: 'Track batches / lots', type: 'select', opts: 'yesNo', hint: 'Turn on only when this Article needs supplier or lot traceability.' },
      { key: 'expiryTracking', label: 'Require expiry date when receiving', type: 'select', opts: 'yesNo', hint: 'Turn on for Articles with a real use-by, best-before, or expiry date. Leave off for fresh produce and non-expiring Articles.' },
      { key: 'requiresDeliveryTemperature', label: 'Require HACCP delivery temperature', type: 'select', opts: 'yesNo', hint: 'Turn on for chilled, frozen or temperature-sensitive deliveries that require a measured loading-bay temperature.' },
    ],
  },
  categories: {
    title: 'Item Grouping', sub: 'Major Group → Item Group → Items', icon: 'account_tree', add: 'Create group', singular: 'Group', prefix: 'CAT-', editable: true,
    cols: [
      { key: 'name', label: 'Group', w: 'minmax(0,1.8fr)', kind: 'bold' },
      { key: 'groupType', label: 'Level', w: '1fr', kind: 'status' },
      { key: 'code', label: 'Code', w: '1fr', kind: 'mono' },
      { key: 'parent', label: 'Major group', w: '1.2fr', kind: 'text' },
      { key: 'itemsCount', label: 'Items', w: '90px', kind: 'num', align: 'right' },
      { key: 'status', label: 'Status', w: '110px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'name', label: 'Group name', type: 'text', placeholder: 'e.g. Beverages or Soft Drinks' },
      { key: 'code', label: 'Code', type: 'text', placeholder: 'Generated after saving', hint: 'Generated automatically from the group name.' },
      { key: 'parent', label: 'Major group (optional)', type: 'select', opts: 'categoryParents', hint: 'Leave blank to create a Major Group. Select a Major Group to create an Item Group beneath it.' },
      { key: 'description', label: 'Description', type: 'textarea' },
      { key: 'status', label: 'Status', type: 'select', opts: 'genStatus' },
    ],
  },
  uoms: {
    title: 'Units of Measure', sub: 'Measurement units used for items', icon: 'straighten', add: 'Add unit', singular: 'Unit', prefix: 'UOM-', editable: true,
    cols: [
      { key: 'name', label: 'Unit', w: 'minmax(0,1.6fr)', kind: 'bold' },
      { key: 'abbr', label: 'Abbreviation', w: '1.2fr', kind: 'mono' },
      { key: 'itemsCount', label: 'Items', w: '110px', kind: 'num', align: 'right' },
    ],
    fields: [
      { key: 'name', label: 'Unit name', type: 'text' },
      { key: 'abbr', label: 'Abbreviation', type: 'text' },
    ],
  },
  itemUnits: {
    title: 'Article Unit Conversions', sub: 'Controlled purchase and issue units converted into each article’s base stock unit', icon: 'calculate', add: 'Add conversion', singular: 'Article Unit Conversion', editable: true,
    cols: [
      { key: 'item', label: 'Article', w: 'minmax(0,1.5fr)', kind: 'bold' },
      { key: 'sku', label: 'SKU', w: '1fr', kind: 'mono' },
      { key: 'unit', label: 'Selected unit', w: '1fr', kind: 'text' },
      { key: 'role', label: 'Used for', w: '1fr', kind: 'status' },
      { key: 'baseEquivalent', label: 'Base equivalent', w: 'minmax(0,1.4fr)', kind: 'text' },
      { key: 'sellingPrice', label: 'Selling price', w: '110px', kind: 'money2', align: 'right' },
      { key: 'status', label: 'Status', w: '90px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'item', label: 'Article', type: 'select', opts: 'items' },
      { key: 'role', label: 'How this unit is used', type: 'select', opts: 'unitRoles' },
      { key: 'unit', label: 'Purchase, issue, alternate, or base unit', type: 'select', opts: 'uoms' },
      { key: 'conversionFactor', label: 'Number of base units in one selected unit', type: 'number' },
      { key: 'sellingPrice', label: 'Optional selling price per selected unit', type: 'number' },
      { key: 'status', label: 'Status', type: 'select', opts: 'genStatus' },
    ],
  },
  locations: {
    title: 'Store Locations', sub: 'Stores and storage points', icon: 'warehouse', add: 'Create store', singular: 'Store', prefix: 'LOC-', editable: true,
    cols: [
      { key: 'name', label: 'Location', w: 'minmax(0,1.5fr)', kind: 'bold' },
      { key: 'branch', label: 'Branch', w: '1.4fr', kind: 'text' },
      { key: 'type', label: 'Issuing role', w: '1fr', kind: 'status' },
      { key: 'itemsCount', label: 'Items', w: '100px', kind: 'num', align: 'right' },
      { key: 'status', label: 'Status', w: '110px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'name', label: 'Location name', type: 'text' },
      { key: 'branch', label: 'Branch', type: 'select', opts: 'branches' },
      { key: 'address', label: 'Address', type: 'textarea' },
      { key: 'isDefault', label: 'Default issuing store for this branch', type: 'select', opts: 'yesNo' },
      { key: 'status', label: 'Status', type: 'select', opts: 'genStatus' },
    ],
  },
  suppliers: {
    title: 'Suppliers', sub: 'Vendors supplying your property', icon: 'local_shipping', add: 'Add supplier', singular: 'Supplier', prefix: 'SUP-', editable: true,
    cols: [
      { key: 'name', label: 'Supplier', w: 'minmax(0,1.5fr)', kind: 'bold' },
      { key: 'contact', label: 'Contact', w: '1.2fr', kind: 'text' },
      { key: 'phone', label: 'Phone', w: '1.3fr', kind: 'mono' },
      { key: 'email', label: 'Email', w: 'minmax(0,1.4fr)', kind: 'text' },
      { key: 'paymentTerms', label: 'Payment Terms', w: '1fr', kind: 'text' },
      { key: 'status', label: 'Status', w: '110px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'name', label: 'Supplier name', type: 'text' },
      { key: 'contact', label: 'Contact person', type: 'text' },
      { key: 'phone', label: 'Phone', type: 'text', hint: 'Uganda format: 0701234567 or +256701234567' },
      { key: 'email', label: 'Email', type: 'text' },
      { key: 'address', label: 'Address', type: 'textarea' },
      { key: 'tinNumber', label: 'Tax identification number', type: 'text' },
      { key: 'registrationNumber', label: 'Registration number (optional)', type: 'text' },
      { key: 'paymentTerms', label: 'Payment terms', type: 'text', placeholder: 'Net 30', hint: 'Examples: Net 30, Net 15, Cash on Delivery.' },
      { key: 'status', label: 'Status', type: 'select', opts: 'supStatus' },
    ],
  },
  supplierItems: {
    title: 'Supplier Catalogue', sub: 'Multiple suppliers can quote the same article; Procurement compares their current offers', icon: 'contract', add: 'Add quotation', singular: 'Supplier Quotation', editable: true,
    cols: [
      { key: 'supplier', label: 'Supplier', w: 'minmax(0,1.4fr)', kind: 'bold' },
      { key: 'article', label: 'Article', w: 'minmax(0,1.5fr)', kind: 'text' },
      { key: 'articleSku', label: 'Article SKU', w: '1fr', kind: 'mono' },
      { key: 'category', label: 'Category', w: '1fr', kind: 'text' },
      { key: 'supplierSku', label: 'Supplier Ref.', w: '1fr', kind: 'mono' },
      { key: 'quotationReference', label: 'Quote Ref.', w: '1fr', kind: 'mono' },
      { key: 'unit', label: 'Purchase Unit', w: '1fr', kind: 'text' },
      { key: 'price', label: 'Quoted Price', w: '110px', kind: 'money2', align: 'right' },
      { key: 'pricePosition', label: 'Comparison', w: '95px', kind: 'status' },
      { key: 'minimumOrder', label: 'Minimum', w: '85px', kind: 'num', align: 'right' },
      { key: 'leadTime', label: 'Lead Days', w: '85px', kind: 'num', align: 'right' },
      { key: 'historyCount', label: 'Price changes', w: '90px', kind: 'num', align: 'right' },
      { key: 'status', label: 'Status', w: '90px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'supplier', label: 'Supplier', type: 'select', opts: 'suppliers' },
      { key: 'article', label: 'Article', type: 'select', opts: 'items' },
      { key: 'unit', label: 'Purchase unit', type: 'select', opts: 'uoms' },
      { key: 'supplierSku', label: 'Supplier catalogue reference', type: 'text' },
      { key: 'quotationReference', label: 'Supplier quotation number', type: 'text' },
      { key: 'quotationValidUntil', label: 'Quotation valid until', type: 'date' },
      { key: 'price', label: 'Quoted unit price', type: 'number' },
      { key: 'currency', label: 'Currency', type: 'select', opts: 'currencies', hint: 'UGX is selected by default. Choose the currency stated on the supplier quotation.' },
      { key: 'effectiveFrom', label: 'Effective from', type: 'date' },
      { key: 'minimumOrder', label: 'Minimum order quantity', type: 'number' },
      { key: 'leadTime', label: 'Lead time in days', type: 'number' },
      { key: 'lastQuoted', label: 'Last quoted date', type: 'date' },
      { key: 'status', label: 'Status', type: 'select', opts: 'genStatus' },
    ],
  },
  departments: {
    title: 'Departments', sub: 'Hotel departments and operating cost centres', icon: 'account_tree', add: 'Create department', singular: 'Department', prefix: 'DEP-', editable: true,
    cols: [
      { key: 'name', label: 'Department', w: 'minmax(0,1.8fr)', kind: 'bold' },
      { key: 'description', label: 'Description', w: 'minmax(0,2fr)', kind: 'text' },
      { key: 'employeeCount', label: 'Employees', w: '100px', kind: 'num', align: 'right' },
      { key: 'status', label: 'Status', w: '110px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'name', label: 'Department name', type: 'text' },
      { key: 'description', label: 'Purpose and responsibilities', type: 'textarea' },
      { key: 'status', label: 'Status', type: 'select', opts: 'genStatus' },
    ],
  },
  employees: {
    title: 'Employees', sub: 'Employee profiles, assignments and system access', icon: 'badge', add: 'Register employee', singular: 'Employee', prefix: 'EMP-', editable: true,
    cols: [
      { key: 'name', label: 'Employee', w: 'minmax(0,1.6fr)', kind: 'bold' },
      { key: 'employeeCode', label: 'Employee ID', w: '1fr', kind: 'mono' },
      { key: 'department', label: 'Department', w: '1.2fr', kind: 'text' },
      { key: 'designation', label: 'Job title', w: '1.3fr', kind: 'text' },
      { key: 'contact', label: 'Contact', w: '1.1fr', kind: 'mono' },
      { key: 'dateJoined', label: 'Joined', w: '1fr', kind: 'text' },
      { key: 'status', label: 'Employment', w: '100px', kind: 'status', align: 'right' },
      { key: 'accessStatus', label: 'System access', w: '1.1fr', kind: 'text' },
    ],
    fields: [
      { key: 'firstName', label: 'First name', type: 'text' },
      { key: 'lastName', label: 'Last name', type: 'text' },
      { key: 'email', label: 'Work email', type: 'text' },
      { key: 'contact', label: 'Phone number', type: 'text', hint: 'Uganda format: 0701234567 or +256701234567' },
      { key: 'branch', label: 'Branch', type: 'select', opts: 'branches' },
      { key: 'department', label: 'Department', type: 'select', opts: 'departments' },
      { key: 'designation', label: 'Job title', type: 'text' },
      { key: 'gender', label: 'Gender', type: 'select', opts: 'gender' },
      { key: 'dateJoined', label: 'Date joined', type: 'date' },
      { key: 'address', label: 'Address', type: 'textarea' },
      { key: 'status', label: 'Employment status', type: 'select', opts: 'genStatus' },
    ],
  },
  balances: {
    title: 'Stock Balances', sub: 'Live quantities by item and store', icon: 'equalizer',
    cols: [
      { key: 'item', label: 'Item', w: 'minmax(0,1.7fr)', kind: 'bold' },
      { key: 'store', label: 'Store', w: '1.3fr', kind: 'text' },
      { key: 'onHand', label: 'On hand', w: '100px', kind: 'num', align: 'right' },
      { key: 'reserved', label: 'Reserved', w: '100px', kind: 'num', align: 'right' },
      { key: 'available', label: 'Available', w: '100px', kind: 'num', align: 'right' },
      { key: 'value', label: 'Value', w: '110px', kind: 'money', align: 'right' },
    ],
  },
  ledgers: {
    title: 'Stock Ledgers', sub: 'All stock in / out transactions', icon: 'menu_book',
    cols: [
      { key: 'date', label: 'Date', w: '1.1fr', kind: 'text' },
      { key: 'item', label: 'Item', w: 'minmax(0,1.6fr)', kind: 'bold' },
      { key: 'type', label: 'Type', w: '90px', kind: 'status' },
      { key: 'qty', label: 'Qty', w: '80px', kind: 'num', align: 'right' },
      { key: 'ref', label: 'Reference', w: '1.1fr', kind: 'mono' },
      { key: 'balance', label: 'Balance', w: '90px', kind: 'num', align: 'right' },
    ],
  },
  batches: {
    title: 'Inventory Batches', sub: 'Batch tracking and expiry', icon: 'layers',
    cols: [
      { key: 'batch', label: 'Batch', w: '1.1fr', kind: 'mono' },
      { key: 'item', label: 'Item', w: 'minmax(0,1.6fr)', kind: 'bold' },
      { key: 'qty', label: 'Qty', w: '80px', kind: 'num', align: 'right' },
      { key: 'expiry', label: 'Expiry', w: '1.1fr', kind: 'text' },
      { key: 'store', label: 'Store', w: '1.2fr', kind: 'text' },
      { key: 'status', label: 'Status', w: '100px', kind: 'status', align: 'right' },
    ],
  },
  reorderRules: {
    title: 'Reorder Rules', sub: 'Low-stock triggers for hotel purchases', icon: 'notification_important', add: 'Add rule', singular: 'Reorder Rule', editable: true,
    cols: [
      { key: 'item', label: 'Item', w: 'minmax(0,1.7fr)', kind: 'bold' },
      { key: 'store', label: 'Store', w: '1.2fr', kind: 'text' },
      { key: 'minimum', label: 'Minimum', w: '90px', kind: 'num', align: 'right' },
      { key: 'onHand', label: 'On hand', w: '90px', kind: 'num', align: 'right' },
      { key: 'reorderQty', label: 'Reorder qty', w: '110px', kind: 'num', align: 'right' },
      { key: 'supplier', label: 'Supplier', w: '1.4fr', kind: 'text' },
      { key: 'status', label: 'Status', w: '110px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'item', label: 'Item', type: 'select', opts: 'items' },
      { key: 'store', label: 'Store', type: 'select', opts: 'locations' },
      { key: 'minimum', label: 'Minimum stock level', type: 'number' },
      { key: 'reorderQty', label: 'Reorder quantity', type: 'number' },
      { key: 'supplier', label: 'Preferred supplier', type: 'select', opts: 'suppliers' },
    ],
  },
  storeRequisitions: {
    title: 'Department Requisitions', sub: 'Create and track department requisitions', icon: 'assignment', add: 'New requisition', singular: 'Department Requisition', editable: true, detail: true,
    cols: [
      { key: 'id', label: 'Request', w: '1.05fr', kind: 'mono' },
      { key: 'date', label: 'Date', w: '100px', kind: 'text' },
      { key: 'department', label: 'Department', w: '1.1fr', kind: 'text' },
      { key: 'itemSummary', label: 'Requested items', w: 'minmax(0,2fr)', kind: 'text' },
      { key: 'count', label: 'Lines', w: '64px', kind: 'num', align: 'right' },
      { key: 'status', label: 'Status', w: '155px', kind: 'status', align: 'right' },
    ],
    fields: [
      { key: 'department', label: 'Department', type: 'select', opts: 'departments' },
      { key: 'store', label: 'Store', type: 'select', opts: 'locations' },
      { key: 'required_date', label: 'Required date', type: 'date' },
      { key: 'purpose', label: 'Purpose', type: 'textarea' },
    ],
  },
  stockIssues: {
    title: 'Stock Issues', sub: 'Approved store requests issued to departments', icon: 'outbox', detail: true,
    cols: [
      { key: 'id', label: 'Issue', w: '1.1fr', kind: 'mono' },
      { key: 'request', label: 'Request', w: '1.1fr', kind: 'mono' },
      { key: 'store', label: 'Store', w: '1.2fr', kind: 'text' },
      { key: 'issuedBy', label: 'Issued by', w: '1.2fr', kind: 'text' },
      { key: 'count', label: 'Items', w: '70px', kind: 'num', align: 'right' },
      { key: 'status', label: 'Status', w: '130px', kind: 'status', align: 'right' },
    ],
  },
  storeReturns: {
    title: 'Store Returns', sub: 'Unused department stock returned to stores', icon: 'assignment_return',
    cols: [
      { key: 'id', label: 'Return', w: '1.1fr', kind: 'mono' },
      { key: 'department', label: 'Department', w: '1.3fr', kind: 'text' },
      { key: 'store', label: 'Store', w: '1.2fr', kind: 'text' },
      { key: 'receivedBy', label: 'Received by', w: '1.2fr', kind: 'text' },
      { key: 'count', label: 'Items', w: '70px', kind: 'num', align: 'right' },
      { key: 'status', label: 'Status', w: '130px', kind: 'status', align: 'right' },
    ],
  },
  requisitions: {
    title: 'Procurement Inbox', sub: 'Store shortages and exceptional purchase requests', icon: 'request_quote', add: 'New purchase request', singular: 'Purchase Request', prefix: 'PR-', editable: true, detail: true,
    cols: [
      { key: 'id', label: 'Requisition', w: '1.1fr', kind: 'mono' },
      { key: 'date', label: 'Date', w: '1fr', kind: 'text' },
      { key: 'sourceLabel', label: 'Source', w: '1.15fr', kind: 'text' },
      { key: 'dept', label: 'Department', w: '1.2fr', kind: 'text' },
      { key: 'count', label: 'Items', w: '70px', kind: 'num', align: 'right' },
      { key: 'total', label: 'Total', w: '110px', kind: 'money', align: 'right' },
      { key: 'status', label: 'Status', w: '120px', kind: 'status', align: 'right' },
    ],
    fields: [
      {
        key: 'procurement_source',
        label: 'Reason for purchase',
        type: 'select',
        opts: 'procurementSources',
        hint: 'Choose the option that best describes why the hotel needs this purchase.',
      },
      {
        key: 'expected_date',
        label: 'Date needed',
        type: 'date',
        hint: 'The date by which the goods or service should be available.',
      },
      {
        key: 'reason',
        label: 'Why is this purchase needed?',
        type: 'textarea',
        placeholder: 'e.g. Replace damaged reception computer',
        hint: 'Briefly explain what is needed and how it will help the hotel.',
      },
      {
        key: 'control_notes',
        label: 'Additional notes (optional)',
        type: 'textarea',
        placeholder: 'Additional purchasing notes',
        hint: 'You can leave this blank if there is nothing else to add.',
      },
      {
        key: 'currency',
        label: 'Payment currency',
        type: 'select',
        opts: 'currencies',
        hint: 'UGX is filled in automatically. Change it only if payment will use another currency.',
      },
    ],
  },
  approvals: {
    title: 'Approvals', sub: 'Requisitions awaiting your decision', icon: 'approval', detail: true,
    cols: [
      { key: 'id', label: 'Requisition', w: '1.1fr', kind: 'mono' },
      { key: 'date', label: 'Date', w: '1fr', kind: 'text' },
      { key: 'dept', label: 'Department', w: '1.2fr', kind: 'text' },
      { key: 'requester', label: 'Requested by', w: '1.2fr', kind: 'text' },
      { key: 'count', label: 'Items', w: '70px', kind: 'num', align: 'right' },
      { key: 'total', label: 'Total', w: '110px', kind: 'money', align: 'right' },
      { key: 'status', label: 'Status', w: '120px', kind: 'status', align: 'right' },
    ],
  },
  orders: {
    title: 'Purchase Orders', sub: 'Orders raised to suppliers', icon: 'receipt_long', detail: true,
    cols: [
      { key: 'id', label: 'PO Number', w: '1.1fr', kind: 'mono' },
      { key: 'supplier', label: 'Supplier', w: 'minmax(0,1.5fr)', kind: 'text' },
      { key: 'date', label: 'Date', w: '1fr', kind: 'text' },
      { key: 'count', label: 'Items', w: '70px', kind: 'num', align: 'right' },
      { key: 'total', label: 'Total', w: '120px', kind: 'money', align: 'right' },
      { key: 'status', label: 'Status', w: '120px', kind: 'status', align: 'right' },
    ],
  },
  grns: {
    title: 'Goods Receipts', sub: 'Goods received against purchase orders', icon: 'move_to_inbox',
    cols: [
      { key: 'id', label: 'GRN Number', w: '1.1fr', kind: 'mono' },
      { key: 'po', label: 'PO', w: '1.1fr', kind: 'mono' },
      { key: 'supplier', label: 'Supplier', w: 'minmax(0,1.5fr)', kind: 'text' },
      { key: 'date', label: 'Date', w: '1.1fr', kind: 'text' },
      { key: 'status', label: 'Status', w: '120px', kind: 'status', align: 'right' },
    ],
  },
  inspections: {
    title: 'Goods Inspections', sub: 'Accepted and rejected received goods', icon: 'fact_check',
    cols: [
      { key: 'id', label: 'Inspection', w: '1.1fr', kind: 'mono' },
      { key: 'grn', label: 'GRN', w: '1.1fr', kind: 'mono' },
      { key: 'inspectedBy', label: 'Inspected by', w: '1.2fr', kind: 'text' },
      { key: 'date', label: 'Date', w: '1fr', kind: 'text' },
      { key: 'deliveryNote', label: 'Delivery note', w: '1.2fr', kind: 'mono' },
      { key: 'status', label: 'Status', w: '140px', kind: 'status', align: 'right' },
    ],
  },
  supplierReturns: {
    title: 'Supplier Returns', sub: 'Rejected or damaged goods returned to suppliers', icon: 'keyboard_return',
    cols: [
      { key: 'id', label: 'Return', w: '1.1fr', kind: 'mono' },
      { key: 'supplier', label: 'Supplier', w: 'minmax(0,1.5fr)', kind: 'text' },
      { key: 'store', label: 'Store', w: '1.2fr', kind: 'text' },
      { key: 'returnedBy', label: 'Returned by', w: '1.2fr', kind: 'text' },
      { key: 'date', label: 'Date', w: '1fr', kind: 'text' },
      { key: 'status', label: 'Status', w: '120px', kind: 'status', align: 'right' },
    ],
  },
}

export const reports: ReportCard[] = [
  {id:'consumptionVariance',title:'Actual vs Theoretical Consumption',desc:'Compare physical count estimates with frozen recipe depletion and recorded waste.',icon:'analytics',grp:'Cost Control Intelligence',source:'backend'},
  {id:'stockLossExceptions',title:'Stock Loss & Waste Exceptions',desc:'Posted stock count differences and documented waste requiring review.',icon:'warning',grp:'Cost Control Intelligence',source:'backend'},
  {id:'menuCostIntelligence',title:'Menu Cost & Profitability',desc:'Net sales, frozen recipe costs, food cost and item contribution.',icon:'restaurant_menu',grp:'Cost Control Intelligence',source:'backend'},
  {id:'supplierDeliveryPerformance',title:'Supplier Delivery Performance',desc:'Measure LPO delivery timeliness, quality, acceptance and open commitments.',icon:'local_shipping',grp:'Cost Control Intelligence',source:'backend'},
  {id:'supplierOrderPriceTrend',title:'Supplier Ordered Price Trends',desc:'Compare real issued purchase prices in base units and matching currency.',icon:'price_change',grp:'Cost Control Intelligence',source:'backend'},
  { id: "issueDeviation", title: "Issue/Transfer Deviation Statistics", desc: "Requested, approved and issued base quantities; outstanding approved demand.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "issueDeviationReason", title: "Issue/Transfer Deviation per Reason Code", desc: "Recorded rejection stage, reason and storekeeper remarks; missing reason shown explicitly.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "requestTransfer", title: "Request and Transfer Report", desc: "Department requests and separate inter-store transfer lines and statuses.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "monthlyStoreBalance", title: "Monthly Store Balance Sheet", desc: "Booked cutoff quantities and historical closing values; prior booked opening evidence.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "dailyOutOfStock", title: "Daily Out of Stock Report", desc: "Current zero-available physical store positions; not historical reconstruction.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "stockForecast", title: "Stock on Hand Forecast", desc: "Usage-based projection over the next 30 days, excluding future receipts.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "articleDocumentHistory", title: "Article History by Document Date", desc: "Stock transactions by accounting date with actual posting timestamp; source document dates need verification.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "bookingJournal", title: "Booking Journal", desc: "Posted inventory ledger movements and immutable transaction values, not external GL journals.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "stockCover", title: "Stock Cover Report", desc: "Estimated days of cover from recent posted consumption.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "stockTakeLinewise", title: "Stock Take Linewise", desc: "Booked stocktake article quantities, variances and historical values.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "usageStatistics", title: "Usage Statistics", desc: "Actual outbound consumption movements, by source and article.", icon: 'description', grp: "Stock Analysis", source: 'backend' },
  { id: "consumptionInventory", title: "Consumption on Inventory", desc: "Booked department net consumption and inventory variance evidence, kept separate.", icon: 'description', grp: "Result", source: 'backend' },
  { id: 'departmentRequests', title: 'Department Request Register', desc: 'Department stock requests, current status and responsible workflow stage.', icon: 'assignment', grp: 'Department & Stores', source: 'backend' },
  { id: 'storeIssues', title: 'Stock Issue Register', desc: 'Stock issued against approved department requests.', icon: 'outbox', grp: 'Department & Stores', source: 'backend' },
  { id: 'purchaseRequisitions', title: 'Purchase Requisition Register', desc: 'Controlled procurement requisitions with department, value and status.', icon: 'request_quote', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'purchaseOrders', title: 'Purchase Register', desc: 'Local Purchase Orders with supplier, value, status and controlled-copy position.', icon: 'receipt_long', grp: 'Purchase Analysis', source: 'backend', controlledDocument: 'lpo' },
  { id: 'goodsReceipts', title: 'Daily Reception Report', desc: 'Goods Received Notes with receipt and posting status.', icon: 'move_to_inbox', grp: 'Stock Analysis', source: 'backend', controlledDocument: 'grn' },
  { id: 'valuation', title: 'Current Inventory Valuation', desc: 'Weighted-average stock value by article and store.', icon: 'savings', grp: 'Stock Analysis', source: 'backend' },
  { id: 'lowstock', title: 'Low Stock / Reorder Alerts', desc: 'Balances at or below effective reorder levels.', icon: 'warning', grp: 'Stock Analysis', source: 'backend' },
  { id: 'movement', title: 'Article History', desc: 'Chronological movements and running balance for an article.', icon: 'sync_alt', grp: 'Stock Analysis', source: 'backend' },
  { id: 'aging', title: 'Batch & Expiry Position', desc: 'Non-depleted batches expiring within the selected period.', icon: 'schedule', grp: 'Stock Analysis', source: 'backend' },
  { id: 'consumption', title: 'Consumption Statistics', desc: 'Outbound quantity by article, store and source.', icon: 'pie_chart', grp: 'Stock Analysis', source: 'backend' },
  { id: 'procurement', title: 'Procurement Status Summary', desc: 'Requisition, LPO and supplier-return totals by status.', icon: 'monitoring', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'pendingActions', title: 'Pending Actions', desc: 'Controlled documents still waiting for the next responsible action.', icon: 'pending_actions', grp: 'Control', source: 'backend' },
  { id: 'exceptions', title: 'Exception Report', desc: 'Overdue deliveries, rejected goods, mismatches and stock variances.', icon: 'report_problem', grp: 'Control', source: 'backend' },
  { id: 'stockMovementControl', title: 'Stock Movement Information', desc: 'Posted receipts, issues, returns, transfers and adjustments.', icon: 'swap_vert', grp: 'Stock Analysis', source: 'backend' },
  { id: 'approvalTrail', title: 'Approval Trail', desc: 'Sequential maker-checker decisions, comments and timestamps.', icon: 'approval', grp: 'Control', source: 'backend' },
  { id: 'directWorkspace', title: 'Direct-to-Workspace', desc: 'Accepted goods delivered directly to an operating department.', icon: 'fork_right', grp: 'Receiving', source: 'backend' },
  { id: 'supplierPriceChanges', title: 'Supplier Price Changes', desc: 'Auditable old-to-new supplier price movements.', icon: 'price_change', grp: 'Supplier Control', source: 'backend' },
  { id: 'managementSummary', title: 'Management Summary', desc: 'Current commitments, exceptions and key operational risk indicators.', icon: 'dashboard_customize', grp: 'Management', source: 'backend' },
  { id: 'dailyActivities', title: 'Daily Crucial Activities', desc: 'Important controlled actions completed during the selected period.', icon: 'today', grp: 'Audit', source: 'backend' },
  { id: 'userActivity', title: 'User Activity', desc: 'Important actions grouped by the responsible system actor.', icon: 'manage_accounts', grp: 'Audit', source: 'backend' },
  { id: 'supplier', title: 'Supplier Directory', desc: 'Supplier contacts and current account status.', icon: 'local_shipping', grp: 'Supplier Control', source: 'local' },
  { id: 'purchasePrices', title: 'Article Purchase Prices', desc: 'Active supplier quotations in purchase and base units.', icon: 'sell', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'purchaseStatisticsItem', title: 'Purchase Statistics per Article', desc: 'Approved LPO quantity and value grouped by article.', icon: 'analytics', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'reorderProposal', title: 'Re-Order Proposal', desc: 'Live replenishment proposals from stock thresholds.', icon: 'shopping_cart_checkout', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'purchaseStatisticsSupplier', title: 'Purchase Statistics per Supplier', desc: 'Approved LPO activity grouped by supplier.', icon: 'local_shipping', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'purchaseReceivingDeviation', title: 'Purchase/Receiving Deviation per Supplier', desc: 'LPO versus GRN quantity variance by supplier.', icon: 'rule', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'abcAnalysis', title: 'ABC Analysis', desc: 'Stock value classification by cumulative inventory value.', icon: 'account_tree', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'priceVariance', title: 'Price Variance Statistics', desc: 'Current supplier quotation spread per article.', icon: 'price_change', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'receiptsJournal', title: 'Summarized Receipts Journal', desc: 'GRN journal with supplier, store and received value.', icon: 'menu_book', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'supplierInvoices', title: 'A/P Reports', desc: 'Supplier invoice amounts, tax and matching state.', icon: 'request_quote', grp: 'Purchase Analysis', source: 'backend' },
  { id: 'salesOverview', title: 'Sales Overview', desc: 'Recorded sales receipts, collections and status.', icon: 'point_of_sale', grp: 'Sales Analysis', source: 'backend' },
  { id: 'salesStatistics', title: 'Sales Article Statistics', desc: 'Completed sale quantity and revenue by article.', icon: 'bar_chart', grp: 'Sales Analysis', source: 'backend' },
  { id: 'salesTaxAnalysis', title: 'Sales Tax Analysis', desc: 'Tax-reporting availability for recorded sales.', icon: 'receipt_long', grp: 'Sales Analysis', source: 'backend' },
  { id: 'salesActivity', title: 'Sales per Activity Type', desc: 'Sales grouped by the configured article business type.', icon: 'category', grp: 'Sales Analysis', source: 'backend' },
  { id: 'articlePotentialUsage', title: 'Article Potential Usage', desc: 'Available stock position for sale or operational use.', icon: 'inventory', grp: 'Sales Analysis', source: 'backend' },
  { id: 'menuEngineering', title: 'Menu Engineering', desc: 'Oracle-style four-quadrant recipe popularity and contribution analysis.', icon: 'restaurant_menu', grp: 'Sales Analysis', source: 'backend' },
  { id: 'requirementsUsage', title: 'Requirements based on Usage', desc: 'Current replenishment needs from live stock thresholds.', icon: 'insights', grp: 'Sales Analysis', source: 'backend' },
  { id: 'costOfSalesLocation', title: 'Cost of Sales Location Summary', desc: 'Posted POS recipe sales and recorded historical cost of sales.', icon: 'storefront', grp: 'Result', source: 'backend' },
  { id: 'warehouseStatistics', title: 'Warehouse Statistics', desc: 'Live stock position, value and reorder exposure by store.', icon: 'warehouse', grp: 'Result', source: 'backend' },
  { id: 'costCenterComparison', title: 'Cost Center Comparison', desc: 'Sales and collection comparison by store/cost center.', icon: 'compare_arrows', grp: 'Result', source: 'backend' },
  { id: 'dailyFood', title: 'Daily Food', desc: 'Major Group sales review for the selected day or period.', icon: 'restaurant', grp: 'Result', source: 'backend' },
  { id: 'groupAnalysis', title: 'Group Analysis', desc: 'Completed sales value and quantity by Major Group.', icon: 'donut_large', grp: 'Result', source: 'backend' },
  { id: 'majorGroupLists', title: 'Major Group Lists', desc: 'Current inventory count and value by Major Group.', icon: 'format_list_bulleted', grp: 'Result', source: 'backend' },
  { id: 'fbResult', title: 'F&B Result', desc: 'Recorded sales revenue less recorded operating expenses.', icon: 'account_balance', grp: 'Result', source: 'backend' },
  { id: 'monthlyReport', title: 'Monthly Report', desc: 'Monthly sales, collections and outstanding balances.', icon: 'calendar_month', grp: 'Result', source: 'backend' },
  { id: 'lastEstimate', title: 'Last Estimate', desc: 'Latest procurement requisition estimates in your scope.', icon: 'calculate', grp: 'Result', source: 'backend' },
  { id: 'fbBudget', title: 'F&B Budget', desc: 'Approved budget position when a budget is posted.', icon: 'account_balance_wallet', grp: 'Result', source: 'backend' },
]


export function getOptions(key: string, data: Record<EntityKey, Row[]>): string[] {
  if (key === 'categoryParents') return (data.categories || []).filter((category) => !category.parentId).map((category) => category.name)
  if (key === 'majorGroups') return (data.categories || []).filter((category) => !category.parentId).map((category) => category.name)
  if (key === 'categories' || key === 'itemGroups') return (data.categories || []).filter((category) => Boolean(category.parentId)).map((category) => category.name)
  if (key === 'uoms') return (data.uoms || []).map((u) => u.name)
  if (key === 'locations') return (data.locations || []).map((l) => l.name)
  if (key === 'branches') return (data.branches || []).map((branch) => branch.name)
  if (key === 'suppliers') return (data.suppliers || []).map((s) => s.name)
  if (key === 'departments') return (data.departments || []).map((d) => d.name)
  if (key === 'employees') return (data.employees || []).map((e) => e.name)
  if (key === 'items') return (data.items || []).map((i) => i.name)
  if (key === 'vatTreatments') return ['VAT applicable (18%)', 'No VAT (0%)']
  if (key === 'businessTypes') return ['Consumable / Operating Expense', 'Resale / Revenue Item', 'Fixed Asset', 'Service']
  if (key === 'unitRoles') return ['Purchase unit', 'Issue unit', 'Alternate unit', 'Base unit']
  if (key === 'reqTypes') return ['department', 'hotel_purchase']
  if (key === 'procurementSources') return ['manual', 'capital_asset', 'emergency', 'project', 'service']
  if (key === 'currencies') return ['UGX', 'KES', 'USD', 'TZS', 'RWF']
  if (key === 'supStatus') return ['Active', 'On hold', 'Inactive']
  if (key === 'genStatus') return ['Active', 'Inactive']
  if (key === 'gender') return ['Female', 'Male']
  if (key === 'yesNo') return ['Yes', 'No']
  return []
}

export function itemStatus(r: Row): string {
  const oh = Number(r.onHand || 0)
  const ro = Number(r.reorder || 0)
  if (ro > 0 && oh <= ro * 0.4) return 'Critical'
  if (oh <= ro) return 'Low'
  return 'OK'
}
