import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { Icon } from '../components/Icon'
import { useApp } from '../state/AppContext'

const text = (value: unknown) => String(value ?? '')
const money = (value: unknown, currency = 'UGX') => {
  const amount = Number(value ?? 0)
  if (!Number.isFinite(amount)) return '—'
  return `${currency || 'UGX'} ${amount.toLocaleString(undefined, { maximumFractionDigits: 2 })}`
}

function SupplierIcon({ active = false }: { active?: boolean }) {
  const color = active ? 'var(--accent)' : 'var(--text-muted)'
  return <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" style={{ flex: 'none', display: 'block' }}>
    <path d="M3.5 8.2h11.8v8.1H3.5V8.2Z" fill={color} opacity=".18" />
    <path d="M15.3 10.3h3.1l2.1 2.4v3.6h-5.2v-6Z" fill={color} opacity=".28" />
    <path d="M4.4 8.2h10.9v8.1H4.4c-.5 0-.9-.4-.9-.9V9.1c0-.5.4-.9.9-.9Zm10.9 2.1h3.1l2.1 2.4v2.7c0 .5-.4.9-.9.9h-4.3v-6Z" stroke={color} strokeWidth="1.55" strokeLinejoin="round" />
    <circle cx="7.2" cy="17.1" r="1.7" fill="var(--surface)" stroke={color} strokeWidth="1.5" />
    <circle cx="17.7" cy="17.1" r="1.7" fill="var(--surface)" stroke={color} strokeWidth="1.5" />
  </svg>
}


function DashboardGlyph({ kind, tone = 'neutral', size = 18 }: { kind: 'suppliers' | 'quotations' | 'flag'; tone?: 'neutral' | 'good' | 'warning'; size?: number }) {
  const palette = tone === 'warning'
    ? { stroke: '#c7791a', fill: 'rgba(199, 121, 26, .14)' }
    : tone === 'good'
      ? { stroke: '#1f8f54', fill: 'rgba(31, 143, 84, .14)' }
      : { stroke: 'var(--accent)', fill: 'rgba(37, 99, 235, .12)' }

  if (kind === 'suppliers') {
    return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ display: 'block' }}>
      <circle cx="9" cy="9" r="3" fill={palette.fill} stroke={palette.stroke} strokeWidth="1.6" />
      <path d="M4.8 18c.7-2.4 2.5-3.7 4.2-3.7s3.5 1.3 4.2 3.7" stroke={palette.stroke} strokeWidth="1.6" strokeLinecap="round" />
      <circle cx="17.2" cy="10.2" r="2.3" fill={palette.fill} stroke={palette.stroke} strokeWidth="1.5" />
      <path d="M14.8 17.3c.5-1.7 1.8-2.7 3.2-2.7 1.2 0 2.4.8 3 2.2" stroke={palette.stroke} strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  }

  if (kind === 'quotations') {
    return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ display: 'block' }}>
      <path d="M7 3.8h6l4 4v10.4c0 1-.8 1.8-1.8 1.8H7c-1 0-1.8-.8-1.8-1.8V5.6C5.2 4.6 6 3.8 7 3.8Z" fill={palette.fill} stroke={palette.stroke} strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M13 3.8v4h4" stroke={palette.stroke} strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M8.5 11.2h5.5M8.5 14.5h7" stroke={palette.stroke} strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  }

  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ display: 'block' }}>
    <path d="M12 3.8 20 6.6v5.1c0 4.1-2.4 7.8-8 8.9-5.6-1.1-8-4.8-8-8.9V6.6l8-2.8Z" fill={palette.fill} stroke={palette.stroke} strokeWidth="1.6" strokeLinejoin="round" />
    <path d="M12 8.1v4.2M12 15.8h.01" stroke={palette.stroke} strokeWidth="1.8" strokeLinecap="round" />
  </svg>
}

function ContactGlyph({ kind, size = 18 }: { kind: 'person' | 'phone' | 'mail' | 'location'; size?: number }) {
  const stroke = 'var(--text-muted)'
  const fill = 'rgba(100, 116, 139, .10)'

  if (kind === 'person') {
    return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ display: 'block' }}>
      <circle cx="12" cy="8.2" r="3.1" fill={fill} stroke={stroke} strokeWidth="1.5" />
      <path d="M6.8 18.5c.7-2.7 2.8-4.2 5.2-4.2s4.5 1.5 5.2 4.2" stroke={stroke} strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  }

  if (kind === 'phone') {
    return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ display: 'block' }}>
      <path d="M8.2 4.9h2.7l1.1 3.2-1.6 1.6c.9 1.8 2.2 3.1 4 4l1.6-1.6 3.2 1.1V16c0 .7-.6 1.3-1.3 1.3A12 12 0 0 1 6.9 6.2c0-.7.6-1.3 1.3-1.3Z" fill={fill} stroke={stroke} strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  }

  if (kind === 'mail') {
    return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ display: 'block' }}>
      <rect x="4" y="6.2" width="16" height="11.6" rx="2" fill={fill} stroke={stroke} strokeWidth="1.5" />
      <path d="M5.5 8l6.5 5.2L18.5 8" stroke={stroke} strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  }

  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ display: 'block' }}>
    <path d="M12 20c3.7-3.8 5.5-6.7 5.5-9.2A5.5 5.5 0 1 0 6.5 10.8C6.5 13.3 8.3 16.2 12 20Z" fill={fill} stroke={stroke} strokeWidth="1.5" strokeLinejoin="round" />
    <circle cx="12" cy="10.6" r="1.9" stroke={stroke} strokeWidth="1.5" />
  </svg>
}

type DrawerTab = 'overview' | 'items' | 'contact'

const initials = (name: unknown) => text(name).trim().split(/\s+/).filter(Boolean).slice(0, 2).map(word => word[0].toUpperCase()).join('') || 'S'
const activeQuote = (row: Record<string, any>) => text(row.status).toLowerCase() === 'active' && !isExpired(row.quotationValidUntil)
const profileIssue = (supplier: Record<string, any>) => !text(supplier.tinNumber).trim() || !text(supplier.contact).trim() || !text(supplier.phone).trim() || paymentTermsInfo(supplier.paymentTerms).invalid || !text(supplier.paymentTerms).trim()
const csvCell = (value: unknown) => '"' + text(value).replace(/^[\s\uFEFF]*[=+@\-]/, match => "'" + match).replace(/"/g, '""') + '"'


function paymentTermsInfo(value: unknown) {
  const raw = text(value).trim()
  if (!raw) return { label: 'Not recorded', invalid: false }
  const compact = raw.replace(/\s+/g, ' ').trim()
  const lower = compact.toLowerCase()
  const net = lower.match(/^net\s*[- ]?\s*(\d{1,3})(?:\s*days?)?$/)
  if (net) return { label: `Net ${net[1]}`, invalid: false }
  if (lower === 'cod' || lower === 'cash on delivery') return { label: 'Cash on Delivery', invalid: false }
  if (lower === 'due on receipt' || lower === 'immediate') return { label: 'Due on Receipt', invalid: false }
  if (lower === 'prepaid' || lower === 'payment in advance' || lower === 'advance payment') return { label: 'Payment in Advance', invalid: false }

  // These are payment methods rather than credit/payment terms. Do not present them as terms.
  if (['bank', 'bank transfer', 'wire transfer', 'mobile money', 'visa', 'card', 'credit card'].includes(lower)) {
    return { label: 'Needs review', invalid: true }
  }
  return { label: compact, invalid: false }
}

function isExpired(dateValue: unknown) {
  const value = text(dateValue).trim()
  if (!value) return false
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return false
  date.setHours(23, 59, 59, 999)
  return date.getTime() < Date.now()
}

export default function SupplierManagement() {
  const app = useApp()
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [category, setCategory] = useState('')
  const [attention, setAttention] = useState(false)
  const [sort, setSort] = useState('name')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)
  const drawerClose = useRef<HTMLButtonElement>(null)
  const returnFocus = useRef<HTMLElement | null>(null)
  const drawerRef = useRef<HTMLElement>(null)
  const [selectedId, setSelectedId] = useState('')
  const [drawerTab, setDrawerTab] = useState<DrawerTab>('overview')
  const suppliers = app.data.suppliers || []
  const supplierItems = app.data.supplierItems || []
  const permissionMetadata = app.user.permissions.length > 0
  const canAddSupplier = app.user.isSuperuser || app.user.permissions.includes('vendors.add_supplier') || (!permissionMetadata && app.user.isStaff)
  const canEditSupplier = app.user.isSuperuser || app.user.permissions.includes('vendors.change_supplier') || (!permissionMetadata && app.user.isStaff)
  const canAddQuote = app.user.isSuperuser || app.user.permissions.includes('inventory.add_supplieritemprice') || (!permissionMetadata && app.user.isStaff)
  const canEditQuote = app.user.isSuperuser || app.user.permissions.includes('inventory.change_supplieritemprice') || (!permissionMetadata && app.user.isStaff)

  const quotesBySupplier = useMemo(() => {
    const map = new Map<string, typeof supplierItems>()
    supplierItems.forEach((row) => {
      const key = text(row.supplierId)
      if (!key) return
      map.set(key, [...(map.get(key) || []), row])
    })
    map.forEach((rows) => rows.sort((a, b) => text(a.article).localeCompare(text(b.article))))
    return map
  }, [supplierItems])

  const activeItemCountBySupplier = useMemo(() => {
    const map = new Map<string, number>()
    quotesBySupplier.forEach((rows, supplierId) => {
      const itemIds = new Set(rows
        .filter(activeQuote)
        .map((row) => text(row.articleId) || text(row.article))
        .filter(Boolean))
      map.set(supplierId, itemIds.size)
    })
    return map
  }, [quotesBySupplier])

  const categories = useMemo(() => [...new Set(supplierItems.map(row => text(row.category).trim()).filter(Boolean))].sort((a,b) => a.localeCompare(b)), [supplierItems])
  const flaggedIds = useMemo(() => new Set(suppliers.filter(supplier => text(supplier.status).toLowerCase() === 'active' && (profileIssue(supplier) || (quotesBySupplier.get(text(supplier.id)) || []).some(row => text(row.status).toLowerCase() === 'active' && isExpired(row.quotationValidUntil)))).map(s => text(s.id))), [suppliers, quotesBySupplier])
  const filtered = useMemo(() => suppliers.filter((supplier) => {
    const supplierId = text(supplier.id)
    const quotes = quotesBySupplier.get(supplierId) || []
    const quoteNames = quotes.map((row) => [row.article,row.articleSku,row.category,row.supplierSku,row.quotationReference].map(text).join(' ')).join(' ')
    const search = [supplier.name,supplier.tinNumber,supplier.registrationNumber,supplier.contact,supplier.phone,supplier.email,supplier.paymentTerms,quoteNames].map(text).join(' ').toLowerCase()
    return (!query.trim() || search.includes(query.trim().toLowerCase())) && (!status || text(supplier.status).toLowerCase() === status) && (!category || quotes.some(q => text(q.category).trim() === category)) && (!attention || flaggedIds.has(supplierId))
  }).sort((a,b) => sort === 'items' ? (activeItemCountBySupplier.get(text(b.id)) || 0) - (activeItemCountBySupplier.get(text(a.id)) || 0) || text(a.name).localeCompare(text(b.name)) : sort === 'name-desc' ? text(b.name).localeCompare(text(a.name)) : text(a.name).localeCompare(text(b.name))), [query, quotesBySupplier, status, category, attention, sort, suppliers, flaggedIds, activeItemCountBySupplier])

  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const visiblePage = Math.min(page, pageCount)
  const pagedSuppliers = filtered.slice((visiblePage - 1) * pageSize, visiblePage * pageSize)
  useEffect(() => { setPage(1) }, [query, status, category, attention, sort, pageSize])

  const selected = suppliers.find((supplier) => text(supplier.id) === selectedId) || null
  const selectedPrices = selected ? (quotesBySupplier.get(text(selected.id)) || []) : []
  const selectedActiveQuotes = selectedPrices.filter(activeQuote).length
  const activeSuppliers = suppliers.filter((supplier) => text(supplier.status).toLowerCase() === 'active').length
  const currentQuotations = supplierItems.filter(activeQuote).length
  const quotedSuppliers = suppliers.filter(supplier => (activeItemCountBySupplier.get(text(supplier.id)) || 0) > 0).length
  const flaggedActions = flaggedIds.size
  const clearFilters = () => { setQuery(''); setStatus(''); setCategory(''); setAttention(false); setSort('name') }
  const exportDirectory = () => {
    const rows = [['Supplier','TIN','Contact','Phone','Email','Payment terms','Current articles','Status'], ...filtered.map(supplier => [supplier.name,supplier.tinNumber,supplier.contact,supplier.phone,supplier.email,paymentTermsInfo(supplier.paymentTerms).label,activeItemCountBySupplier.get(text(supplier.id)) || 0,supplier.status])]
    const csv = rows.map(row => row.map(csvCell).join(',')).join('\r\n')
    const url = URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8;'}))
    const link = document.createElement('a')
    link.href = url; link.download = 'supplier-directory.csv'; document.body.appendChild(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url),1000)
  }

  useEffect(() => {
    if (!selectedId) return undefined
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    drawerClose.current?.focus()
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setSelectedId('')
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', closeOnEscape)
      returnFocus.current?.focus()
    }
  }, [selectedId])

  useEffect(() => {
    if (selectedId && !suppliers.some((supplier) => text(supplier.id) === selectedId)) setSelectedId('')
  }, [selectedId, suppliers])

  const openSupplier = (supplierId: string) => {
    returnFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setSelectedId(supplierId)
    setDrawerTab('overview')
  }
  const closeSupplier = () => setSelectedId('')
  const addQuoteFor = (supplierName: string) => app.openCreate('supplierItems', 'Add supplier quotation', undefined, { supplier: supplierName })

  return <div className="enterprise-workspace supplier-management-screen supplier-directory-premium">
    <header className="sd-heading">
      <div>
        <div className="sd-eyebrow">Procurement <span>/</span> Suppliers</div>
        <h1>Supplier Management</h1>
        <p>Manage supplier relationships, articles and commercial terms.</p>
      </div>
      {canAddSupplier && <button className="sd-primary" type="button" onClick={() => app.openCreate('suppliers', 'Register supplier')}><Icon name="add" size={18} />Register supplier</button>}
    </header>
    <section className="sd-metrics" aria-label="Supplier operational metrics">
      <MetricCard kind="suppliers" label="Active suppliers" value={activeSuppliers} hint={suppliers.length + ' registered suppliers'} tone="good" onClick={() => {clearFilters();setStatus('active')}} selected={status==='active'&&!attention} />
      <MetricCard kind="quotations" label="Current quotations" value={currentQuotations} hint="Active and not expired" />
      <MetricCard kind="suppliers" label="Suppliers with articles" value={quotedSuppliers} hint="Current catalogue coverage" />
      <MetricCard kind="flag" label="Requires attention" value={flaggedActions} hint="Supplier details or expired prices" tone={flaggedActions ? 'warning' : 'good'} onClick={() => {clearFilters();setAttention(true)}} selected={attention} />
    </section>
    <section className="sd-directory" aria-label="Supplier directory">
      <div className="sd-directory-head">
        <div><h2>Supplier directory</h2><p>{filtered.length} of {suppliers.length} suppliers</p></div>
        <button className="sd-secondary" type="button" disabled={!filtered.length} onClick={exportDirectory}><Icon name="download" size={17}/>Export CSV</button>
      </div>
      <div className="sd-filters">
        <label className="sd-search"><Icon name="search" size={19}/><input aria-label="Search suppliers and quotations" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search suppliers, TIN or articles…"/>{query && <button type="button" aria-label="Clear supplier search" onClick={() => setQuery('')}><Icon name="close" size={17}/></button>}</label>
        <select aria-label="Filter suppliers by category" value={category} onChange={e=>setCategory(e.target.value)}><option value="">All categories</option>{categories.map(c=><option key={c}>{c}</option>)}</select>
        <select aria-label="Filter suppliers by status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select>
        <select aria-label="Sort suppliers" value={sort} onChange={e=>setSort(e.target.value)}><option value="name">Name A–Z</option><option value="name-desc">Name Z–A</option><option value="items">Most articles</option></select>
        {(query||category||status||attention||sort!=='name') && <button className="sd-clear" type="button" onClick={clearFilters}>Clear filters</button>}
      </div>
      {attention && <div className="sd-filter-note">Showing suppliers requiring attention <button onClick={()=>setAttention(false)} type="button" aria-label="Remove attention filter"><Icon name="close" size={16}/></button></div>}
      <div className="sd-table-scroll">
        <table className="sd-table">
          <thead><tr><th>Supplier</th><th>TIN</th><th>Primary contact</th><th>Payment terms</th><th className="sd-center">Articles</th><th>Status</th><th><span className="sd-sr-only">Actions</span></th></tr></thead>
          <tbody>{pagedSuppliers.map(supplier=>{
            const id=text(supplier.id), terms=paymentTermsInfo(supplier.paymentTerms), count=activeItemCountBySupplier.get(id)||0
            return <tr key={id}>
              <td><button type="button" className="sd-name-button" onClick={()=>openSupplier(id)}><span className="sd-avatar">{initials(supplier.name)}</span><span><strong>{text(supplier.name)||'Unnamed supplier'}</strong><small>{text(supplier.email)||'No email recorded'}</small></span></button></td>
              <td className="sd-reference">{text(supplier.tinNumber)||'—'}</td>
              <td><strong>{text(supplier.contact)||'Not recorded'}</strong><small>{text(supplier.phone)||'No phone recorded'}</small></td>
              <td>{terms.label}{terms.invalid&&<small className="sd-warning">Needs review</small>}</td>
              <td className="sd-center"><span className="sd-count">{count}</span></td>
              <td><Status value={text(supplier.status)}/>{flaggedIds.has(id)&&<small className="sd-warning">Review required</small>}</td>
              <td><button type="button" className="sd-open" title="View supplier" aria-label={'Open '+text(supplier.name)+' supplier details'} onClick={()=>openSupplier(id)}><Icon name="chevron_right" size={19}/></button></td>
            </tr>
          })}</tbody>
        </table>
        {!filtered.length && <div className="sd-empty"><Icon name="search_off" size={28}/><strong>{suppliers.length?'No matching suppliers':'No suppliers registered'}</strong><p>{suppliers.length?'Change your filters to find a supplier.':'Register a supplier to start building your directory.'}</p>{suppliers.length>0?<button className="sd-secondary" type="button" onClick={clearFilters}>Clear filters</button>:canAddSupplier&&<button className="sd-primary" type="button" onClick={()=>app.openCreate('suppliers','Register supplier')}>Register supplier</button>}</div>}
      </div>
      <footer className="sd-pagination">
        <span>Showing {filtered.length?(visiblePage-1)*pageSize+1:0}–{Math.min(visiblePage*pageSize,filtered.length)} of {filtered.length}</span>
        <label>Rows <select aria-label="Suppliers per page" value={pageSize} onChange={e=>setPageSize(Number(e.target.value))}>{[10,25,50].map(n=><option key={n}>{n}</option>)}</select></label>
        <nav aria-label="Supplier list pages"><button type="button" disabled={visiblePage===1} onClick={()=>setPage(p=>Math.max(1,p-1))}>Previous</button><span>{visiblePage} / {pageCount}</span><button type="button" disabled={visiblePage===pageCount} onClick={()=>setPage(p=>Math.min(pageCount,p+1))}>Next</button></nav>
      </footer>
    </section>

    {selected && <>
      <div className="supplier-drawer-backdrop" aria-hidden="true" onClick={closeSupplier} />
      <aside className="supplier-detail-drawer sd-premium-drawer" ref={drawerRef} role="dialog" aria-modal="true" aria-labelledby="supplier-drawer-title">
        <header className="supplier-drawer-header">
          <div className="supplier-drawer-title-wrap">
            <span className="supplier-drawer-icon sd-avatar">{initials(selected.name)}</span>
            <div>
              <small>Supplier</small>
              <h2 id="supplier-drawer-title">{text(selected.name) || 'Supplier details'}</h2>
            </div>
          </div>
          <div className="supplier-drawer-actions">
            <Status value={text(selected.status)} />
            {canEditSupplier && <button type="button" onClick={() => app.openEdit(text(selected.id), 'suppliers')} style={secondary}><Icon name="edit" size={16} />Edit</button>}
            <button type="button" onClick={closeSupplier} className="supplier-drawer-close" ref={drawerClose} aria-label="Close supplier details"><Icon name="close" size={21} /></button>
          </div>
        </header>

        <nav className="supplier-drawer-tabs" role="tablist" aria-label="Supplier details tabs">
          <DrawerTabButton active={drawerTab === 'overview'} onClick={() => setDrawerTab('overview')}>Overview</DrawerTabButton>
          <DrawerTabButton active={drawerTab === 'items'} onClick={() => setDrawerTab('items')}>Items &amp; Quotations</DrawerTabButton>
          <DrawerTabButton active={drawerTab === 'contact'} onClick={() => setDrawerTab('contact')}>Contact Details</DrawerTabButton>
        </nav>

        <div className="supplier-drawer-body">
          {drawerTab === 'overview' && <SupplierOverview supplier={selected} activeItems={activeItemCountBySupplier.get(text(selected.id)) || 0} activeQuotes={selectedActiveQuotes} totalQuotes={selectedPrices.length} />}

          {drawerTab === 'items' && <SupplierItemsTab
            supplier={selected}
            rows={selectedPrices}
            canAdd={canAddQuote}
            canEdit={canEditQuote}
            onAdd={() => addQuoteFor(text(selected.name))}
            onAll={() => app.navTo('supplierItems', 'Supplier quotations')}
            onEdit={(id) => app.openEdit(id, 'supplierItems')}
          />}

          {drawerTab === 'contact' && <SupplierContact supplier={selected} />}
        </div>
      </aside>
    </>}
  </div>
}

function MetricCard({ kind, label, value, hint, tone = 'neutral', onClick, selected = false }: { kind: 'suppliers' | 'quotations' | 'flag'; label: string; value: number; hint: string; tone?: 'neutral' | 'good' | 'warning'; onClick?: () => void; selected?: boolean }) {
  const content = <><div className="sd-metric-top"><span>{label}</span><span className={'sd-metric-icon '+tone}><DashboardGlyph kind={kind} tone={tone} size={19}/></span></div><strong>{value.toLocaleString()}</strong><small>{hint}</small></>
  return onClick ? <button type="button" className={'sd-metric '+tone+(selected?' is-selected':'')} aria-pressed={selected} onClick={onClick}>{content}</button> : <article className={'sd-metric '+tone}>{content}</article>
}

function DrawerTabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return <button type="button" className={active ? 'is-active' : ''} onClick={onClick} aria-selected={active} role="tab">{children}</button>
}

function SupplierOverview({ supplier, activeItems, activeQuotes, totalQuotes }: { supplier: Record<string, any>; activeItems: number; activeQuotes: number; totalQuotes: number }) {
  const terms = paymentTermsInfo(supplier.paymentTerms)
  return <div className="supplier-tab-section">
    <div className="supplier-section-heading">
      <div><h3>Supplier overview</h3><p>Core registration and commercial information.</p></div>
    </div>

    <div className="supplier-field-grid">
      <FieldSlot label="TIN" value={text(supplier.tinNumber) || 'Not recorded'} mono />
      <FieldSlot label="Registration number" value={text(supplier.registrationNumber) || 'Not recorded'} mono />
      <FieldSlot label="Payment terms" value={terms.label} warning={terms.invalid ? 'The stored value appears to be a payment method. Update it to terms such as Net 30.' : undefined} />
      <FieldSlot label="Address" value={text(supplier.address) || 'Not recorded'} wide />
    </div>

    <div className="supplier-overview-stats">
      <MiniStat label="Active items" value={activeItems} />
      <MiniStat label="Active quotations" value={activeQuotes} />
      <MiniStat label="Quotation records" value={totalQuotes} />
    </div>
  </div>
}

function SupplierContact({ supplier }: { supplier: Record<string, any> }) {
  return <div className="supplier-tab-section">
    <div className="supplier-section-heading"><div><h3>Contact details</h3><p>Primary contact information for supplier communication.</p></div></div>
    <div className="supplier-contact-list">
      <ContactRow kind="person" label="Primary contact person" value={text(supplier.contact) || 'Not recorded'} />
      <ContactRow kind="phone" label="Phone" value={text(supplier.phone) || 'Not recorded'} />
      <ContactRow kind="mail" label="Email" value={text(supplier.email) || 'Not recorded'} />
      <ContactRow kind="location" label="Address" value={text(supplier.address) || 'Not recorded'} />
    </div>
  </div>
}

function SupplierItemsTab({ supplier, rows, canAdd, canEdit, onAdd, onAll, onEdit }: { supplier: Record<string, any>; rows: any[]; canAdd: boolean; canEdit: boolean; onAdd: () => void; onAll: () => void; onEdit: (id: string) => void }) {
  return <div className="supplier-tab-section supplier-items-section">
    <div className="supplier-section-heading supplier-items-heading">
      <div><h3>Items &amp; quotations</h3><p>Articles supplied by {text(supplier.name)} and their current quotation records.</p></div>
      <div className="supplier-inline-actions">
        {canAdd && <button type="button" onClick={onAdd} style={primaryCompact}><Icon name="add" size={16} />Add quotation</button>}
        <button type="button" onClick={onAll} style={secondary}><Icon name="request_quote" size={16} />All quotations</button>
      </div>
    </div>

    <div className="supplier-items-table-wrap">
      <div className="supplier-items-table" role="table">
        <div className="supplier-items-head" role="row">
          <span role="columnheader">Item SKU</span>
          <span role="columnheader">Name</span>
          <span role="columnheader">UOM</span>
          <span role="columnheader">Reference No.</span>
          <span role="columnheader">Quoted Price</span>
          <span role="columnheader">Status</span>
          <span aria-hidden="true" />
        </div>
        {rows.map((row) => <div className="supplier-items-row" role="row" key={text(row.id)}>
          <span role="cell" className="supplier-mono-cell">{text(row.articleSku) || '—'}</span>
          <span role="cell"><strong className="supplier-table-primary">{text(row.article) || 'Unnamed article'}</strong><small className="supplier-table-secondary">{text(row.category) || 'No item group'}</small></span>
          <span role="cell">{text(row.unit) || '—'}</span>
          <span role="cell" className="supplier-mono-cell">{text(row.supplierSku) || text(row.quotationReference) || '—'}</span>
          <span role="cell"><strong className="supplier-table-primary">{money(row.price, text(row.currency) || 'UGX')}</strong>{row.quotationValidUntil && <small className={`supplier-table-secondary${isExpired(row.quotationValidUntil) ? ' is-expired' : ''}`}>{isExpired(row.quotationValidUntil) ? 'Expired ' : 'Valid to '}{text(row.quotationValidUntil)}</small>}</span>
          <span role="cell"><Status value={text(row.status)} /></span>
          <span role="cell">{canEdit && <button type="button" onClick={() => onEdit(text(row.id))} title="Edit supplier quotation" aria-label={`Edit ${text(row.article)} quotation`} className="supplier-item-edit"><Icon name="edit" size={16} /></button>}</span>
        </div>)}
        {!rows.length && <div className="supplier-drawer-empty"><Icon name="request_quote" size={28} color="var(--text-faint)" /><strong>No supplied items yet</strong><span>This supplier does not yet have an article quotation.</span>{canAdd && <button type="button" onClick={onAdd} style={{ ...primaryCompact, marginTop: 10 }}><Icon name="add" size={16} />Add quotation</button>}</div>}
      </div>
    </div>
  </div>
}

function FieldSlot({ label, value, mono = false, wide = false, warning }: { label: string; value: string; mono?: boolean; wide?: boolean; warning?: string }) {
  return <div className={`supplier-field-slot${wide ? ' is-wide' : ''}`}>
    <span>{label}</span>
    <strong className={mono ? 'supplier-mono-cell' : ''}>{value}</strong>
    {warning && <small className="supplier-field-warning"><Icon name="warning" size={15} />{warning}</small>}
  </div>
}

function MiniStat({ label, value }: { label: string; value: number }) {
  return <div className="supplier-mini-stat"><strong>{value.toLocaleString()}</strong><span>{label}</span></div>
}

function ContactRow({ kind, label, value }: { kind: 'person' | 'phone' | 'mail' | 'location'; label: string; value: string }) {
  return <div className="supplier-contact-row"><span className="supplier-contact-icon"><ContactGlyph kind={kind} size={19} /></span><div><span>{label}</span><strong>{value}</strong></div></div>
}

function Status({ value }: { value: string }) {
  const active = value.toLowerCase() === 'active'
  return <span className={`supplier-status ${active ? 'is-active' : 'is-inactive'}`}><span />{value || 'Inactive'}</span>
}

const control: CSSProperties = { height: 38, border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: 'var(--text)', padding: '0 10px', font: 'inherit', fontSize: 12, outline: 'none' }
const primary: CSSProperties = { minHeight: 38, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 7, padding: '0 14px', border: 0, borderRadius: 7, background: 'var(--accent)', color: '#fff', font: 'inherit', fontSize: 12, fontWeight: 700, cursor: 'pointer' }
const primaryCompact: CSSProperties = { minHeight: 34, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 6, padding: '0 10px', border: 0, borderRadius: 7, background: 'var(--accent)', color: '#fff', font: 'inherit', fontSize: 12, fontWeight: 700, cursor: 'pointer' }
const secondary: CSSProperties = { minHeight: 34, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 6, padding: '0 10px', border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: 'var(--text-muted)', font: 'inherit', fontSize: 12, fontWeight: 650, cursor: 'pointer' }
