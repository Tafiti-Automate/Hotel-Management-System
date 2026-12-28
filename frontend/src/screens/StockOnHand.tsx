import { signalStyle, recordedNumber } from '../lib/operationalSignals'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Icon } from '../components/Icon'
import { captureSessionGuard, errorMessage, getSessionGeneration, readBackendRecords } from '../lib/api'
import type { Row } from '../lib/data'
import { workspaceScope } from '../features/shared/registerContinuity'
import { quantityText, stockNumber, quantitySort, stockPosition, recordedValuation, valuationText } from '../features/shared/stockVisibility'
import { canAccessRoute } from '../lib/access'
import { useApp } from '../state/AppContext'
import '../stock-on-hand.css'

const id = (value: unknown) => String(value ?? '')
const qty = quantityText

function updatedAt(value: unknown) {
  const raw = id(value)
  if (!raw) return '—'
  const date = new Date(raw)
  if (Number.isNaN(date.getTime())) return raw
  return date.toLocaleString('en-UG', {
    day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

export default function StockOnHand() {
  const app = useApp()
  return <ScopedStockOnHand key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'stock-on-hand')} />
}
function ScopedStockOnHand() {
  const app = useApp()
  const isCostController = app.user.role.trim().toLowerCase() === 'cost controller'
  const [balances, setBalances] = useState<Row[]>([])
  const [stores, setStores] = useState<Row[]>([])
  const [unpostedGrns, setUnpostedGrns] = useState<Row[]>([])
  const [storeId, setStoreId] = useState('')
  const [query, setQuery] = useState('')
  const [searchDraft, setSearchDraft] = useState('')
  const [articleId, setArticleId] = useState('')
  const [majorGroup, setMajorGroup] = useState('')
  const [category, setCategory] = useState('')
  const [stockState, setStockState] = useState<'all' | 'positive' | 'zero' | 'below-minimum' | 'critical'>('all')
  const [sortBy, setSortBy] = useState<'article' | 'store' | 'quantity' | 'value'>('article')
  const [lowOnly, setLowOnly] = useState(false)
  const [sortByStore, setSortByStore] = useState(false)
  const [useBaseUnits, setUseBaseUnits] = useState(true)
  // The frequently used filters are always available in the results toolbar.
  // Keep the full control form available without making every visit begin in
  // a dense configuration state.
  const [optionsOpen, setOptionsOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState('')
  const [grnError, setGrnError] = useState('')
  const [storeError, setStoreError] = useState('')
  const requestId = useRef(0)
  const selected = balances.find(row => id(row.id) === selectedId) || null
  const isStoreKeeper = app.user.role.trim().toLowerCase() === 'store keeper'

  const load = useCallback(async () => {
    const version = ++requestId.current
    const sessionCurrent = captureSessionGuard()
    const current = () => version === requestId.current && sessionCurrent()
    setLoading(true)
    setError('')
    setGrnError('')
    setStoreError('')
    try {
      const [balanceResult, storeResult, grnResult] = await Promise.allSettled([
        readBackendRecords('inventory-balances'),
        readBackendRecords('stores'),
        isStoreKeeper
          ? readBackendRecords('grns/unposted-queue')
          : Promise.resolve([] as Row[]),
      ])
      if (!current()) return
      if (balanceResult.status === 'rejected') throw balanceResult.reason
      setBalances(balanceResult.value)
      if (storeResult.status === 'fulfilled') setStores(app.user.deploymentProfile === 'combined' ? storeResult.value.filter(store=>id(store.branch)===id(app.user.branchId)) : storeResult.value)
      else { setStores([]); setStoreError('Store directory unavailable. Showing only stores evidenced in balances.') }
      setUnpostedGrns(grnResult.status === 'fulfilled' ? grnResult.value : [])
      if(grnResult.status === 'rejected') setGrnError('Legacy unposted GRN queue unavailable. Refresh before checking exceptions.')
    } catch (reason) {
      if (!current()) return
      const detail = errorMessage(reason)
      setBalances([]); setStores([]); setUnpostedGrns([]); setSelectedId('')
      setError(detail)
      app.showWorkflowAlert('Stock on Hand unavailable', detail)
    } finally {
      if (current()) setLoading(false)
    }
  }, [app.showWorkflowAlert, app.user.deploymentProfile, app.user.branchId, isStoreKeeper])

  useEffect(() => { void load(); return () => { requestId.current++ } }, [load])
  useEffect(()=>{
    const refresh=()=>{if(document.visibilityState==='visible')void load()}
    window.addEventListener('focus',refresh)
    return()=>window.removeEventListener('focus',refresh)
  },[load])

  const storeOptions = useMemo(() => {
    if (stores.length) return stores
    const unique = new Map<string, Row>()
    balances.forEach((row) => {
      const key = id(row.store)
      if (key && !unique.has(key)) unique.set(key, { id: key, name: id(row.store_name) || 'Store' })
    })
    return Array.from(unique.values())
  }, [balances, stores])

  const categoryOptions = useMemo(() => Array.from(new Set(
    balances.map((row) => id(row.category_name)).filter(Boolean),
  )).sort((left, right) => left.localeCompare(right)), [balances])

  const majorGroups = useMemo(
    () => app.data.categories.filter((row) => !id(row.parentId)).slice().sort((left, right) => id(left.name).localeCompare(id(right.name))),
    [app.data.categories],
  )
  const categoryToMajor = useMemo(() => {
    const map = new Map<string, string>()
    app.data.categories.forEach((row) => {
      if (!id(row.parentId)) map.set(id(row.name), id(row.name))
      else {
        const parent = app.data.categories.find((candidate) => id(candidate.id) === id(row.parentId))
        if (parent) map.set(id(row.name), id(parent.name))
      }
    })
    return map
  }, [app.data.categories])
  const itemGroups = useMemo(
    () => categoryOptions.filter((name) => !majorGroup || categoryToMajor.get(name) === majorGroup),
    [categoryOptions, categoryToMajor, majorGroup],
  )
  const articleOptions = useMemo(() => {
    const options = new Map<string, { id: string; label: string }>()
    balances.forEach((row) => {
      const key = id(row.item)
      if (!key || options.has(key)) return
      options.set(key, { id: key, label: `${id(row.item_name) || 'Article'}${row.item_sku ? ` · ${id(row.item_sku)}` : ''}` })
    })
    return Array.from(options.values()).sort((left, right) => left.label.localeCompare(right.label))
  }, [balances])

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered = balances.filter((row) => {
      if (storeId && id(row.store) !== storeId) return false
      if (articleId && id(row.item) !== articleId) return false
      if (majorGroup && categoryToMajor.get(id(row.category_name)) !== majorGroup) return false
      if (category && id(row.category_name) !== category) return false
      const health = stockPosition(row)
      const available = stockNumber(row.available_quantity)
      const needsAttention = ['pending','attention','danger'].includes(health.tone)
      if (lowOnly && !needsAttention) return false
      if (stockState === 'positive' && (available===null || available<=0)) return false
      if (stockState === 'zero' && available!==0) return false
      if (stockState === 'below-minimum' && !needsAttention) return false
      if (stockState === 'critical' && health.label!=='Critical stock') return false
      if (!needle) return true
      return [row.item_name, row.item_sku, `${id(row.item_name)} · ${id(row.item_sku)}`, row.category_name, row.store_name, row.base_unit_name]
        .some((value) => id(value).toLowerCase().includes(needle))
    })
    return filtered.sort((left, right) => {
      if (sortBy === 'quantity') return quantitySort(left.available_quantity, right.available_quantity)
      if (sortBy === 'value') return (id(left.currency)||'UGX').localeCompare(id(right.currency)||'UGX') || quantitySort(left.total_value, right.total_value, true)
      if (sortBy === 'store') return id(left.store_name).localeCompare(id(right.store_name)) || id(left.item_name).localeCompare(id(right.item_name))
      return id(left.item_name).localeCompare(id(right.item_name)) || id(left.store_name).localeCompare(id(right.store_name))
    })
  }, [balances, storeId, articleId, majorGroup, category, categoryToMajor, query, lowOnly, stockState, sortBy])

  const relevantUnposted = storeId
    ? unpostedGrns.filter((grn) =>
        Array.isArray(grn.lines) && grn.lines.some((line: Row) => id(line.store) === storeId),
      )
    : unpostedGrns
  const inventoryValue = recordedValuation(visible, 'total_value')
  const availableValue = recordedValuation(visible, 'available_value')
  const lowCount = visible.filter(row=>['pending','attention','danger'].includes(stockPosition(row).tone)).length
  const stockedCount = visible.filter((row) => (stockNumber(row.quantity_in_stock) ?? -1) > 0).length
  const unknownCount = visible.filter((row) => stockNumber(row.quantity_in_stock) === null).length
  const summaryReady = !loading && !error
  const selectedStore = storeOptions.find((store) => id(store.id) === storeId)
  const articleUnit = (row: Row) => {
    if (useBaseUnits) return null
    return app.data.itemUnits.find((unit) => id(unit.itemId) === id(row.item) && (stockNumber(unit.conversionFactor) ?? 0) > 1 && ['Issue unit', 'Alternate unit', 'Purchase unit'].includes(id(unit.role))) || null
  }
  const displayQuantity = (row: Row, value: unknown) => {
    const unit = articleUnit(row)
    return qty(value, unit ? Number(unit.conversionFactor) : 1)
  }
  const displayUnit = (row: Row) => id(articleUnit(row)?.unit) || id(row.base_unit_name) || 'Unit not recorded'
  const unitCost = (row: Row) => valuationText(row, 'unit_amount', articleUnit(row) ? Number(articleUnit(row)?.conversionFactor) : 1)
  const measured = (row: Row, value: unknown) => {
    const amount = displayQuantity(row,value)
    return amount === 'Not recorded' ? amount : amount + ' ' + displayUnit(row)
  }

  return <div className="soh-page">
    <header className="soh-header">
      <div className="soh-title-wrap">
        <span className="soh-title-icon"><Icon name="inventory_2" size={22} /></span>
        <div>
          <div className="soh-eyebrow">Inventory control</div>
          <h1>Stock on Hand</h1>
          <p>Posted physical, reserved, held and available quantities by store and unit. Cost Control can review balances without posting movements.</p>
        </div>
      </div>
      <button className="soh-refresh" type="button" onClick={() => void load()} disabled={loading}>
        <Icon name="refresh" size={16} />{loading ? 'Refreshing…' : 'Refresh'}
      </button>
    </header>

    {error && <div role="alert" className="soh-error"><Icon name="error" size={17} />{error}</div>}
    {storeError && <p role="status" className="soh-guidance">{storeError}</p>}
    {grnError && <p role="status" className="soh-guidance">{grnError}</p>}

    <section className="soh-kpis" aria-label="Stock summary">
      <Kpi label="Recorded stock value" value={summaryReady ? inventoryValue.text : '—'} detail={inventoryValue.missing ? `Known subtotal; ${inventoryValue.missing} balances not valued` : selectedStore ? id(selectedStore.name) : 'Displayed stock only · WAC'} />
      <Kpi label="Recorded available value" value={summaryReady ? availableValue.text : '—'} detail={availableValue.missing ? `Known subtotal; ${availableValue.missing} balances not valued` : 'Excludes reserved and quarantined stock'} />
      <Kpi label="Stocked positions" value={summaryReady ? String(stockedCount) : '—'} detail={unknownCount ? `${unknownCount} positions not confirmed` : `${visible.length} displayed article-store balances`} />
      <Kpi label="Stock alerts" value={summaryReady ? String(lowCount) : '—'} detail="Low, unavailable or needs reconciliation" warn={lowCount > 0} />
    </section>

    <p className="soh-guidance"><strong>Reading the balances:</strong> Physical is posted stock on hand; reserved and quarantined remain on hand but reduce the server-recorded Available quantity. Check batch expiry before issuing goods. Issued / transferred is cumulative outbound history, not reserved stock. Waste reports only change stock when posted.</p>
    <div className="soh-reference-actions">
      {canAccessRoute(app.user,'batches') && <button type="button" className="soh-refresh" onClick={()=>app.navTo('batches','Inventory batches & expiry')}><Icon name="inventory_2" size={16}/>Batches & expiry</button>}
      {canAccessRoute(app.user,'waste-control') && <button type="button" className="soh-refresh" onClick={()=>app.navTo('waste-control','Waste control')}><Icon name="inventory" size={16}/>Waste control</button>}
    </div>
    {summaryReady && isStoreKeeper && relevantUnposted.length > 0 && <section role="status"
      style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 12, margin: '0 0 14px', padding: '12px 15px', background: 'var(--warn-soft)', border: '1px solid var(--border)', borderRadius: 9, color: 'var(--text)' }}>
      <Icon name="inventory" size={19} color="var(--warn)" />
      <span style={{ flex: 1, fontSize: 12.5 }}>
        <strong>{relevantUnposted.length} legacy/unposted GRN{relevantUnposted.length === 1 ? '' : 's'} awaiting Storekeeper review.</strong>
        {' '}Normal accepted goods from Receiving are already posted automatically. Only these legacy/unposted exceptions require review; check the destination and fiscal period.
      </span>
      <button type="button" onClick={() => app.navTo('grn-posting', 'Post received GRNs')}
        style={{ padding: '8px 11px', border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: 'var(--accent)', cursor: 'pointer', fontWeight: 700 }}>
        Open GRN posting
      </button>
    </section>}
    <section className="soh-options" aria-label="Stock on Hand Control options">
      <button type="button" className="soh-options-title" onClick={() => setOptionsOpen((value) => !value)} aria-expanded={optionsOpen}>
        <span><Icon name="tune" size={17} /><strong>Advanced stock controls</strong><small>Store, article, unit and valuation criteria</small></span>
        <Icon name={optionsOpen ? 'expand_less' : 'expand_more'} size={18} />
      </button>
      {optionsOpen && <div className="soh-option-grid">
        <div className="soh-option-fields">
          <label>Cost Center / Store<select value={storeId} onChange={(event) => setStoreId(event.target.value)}><option value="">{isCostController ? 'All property stores' : 'All assigned stores'}</option>{storeOptions.map((store) => <option key={id(store.id)} value={id(store.id)}>{id(store.name)}</option>)}</select></label>
          <div className="soh-option-checks"><label><input type="checkbox" checked={sortByStore} onChange={(event) => { setSortByStore(event.target.checked); setSortBy(event.target.checked ? 'store' : 'article') }} />Sort by Cost Center / Store</label></div>
          <label>Major Group<select value={majorGroup} onChange={(event) => { setMajorGroup(event.target.value); setCategory('') }}><option value="">All Major Groups</option>{majorGroups.map((group) => <option key={id(group.id)} value={id(group.name)}>{id(group.name)}</option>)}</select></label>
          <label>Item Group<select value={category} onChange={(event) => setCategory(event.target.value)}><option value="">All Item Groups</option>{itemGroups.map((name) => <option key={name} value={name}>{name}</option>)}</select></label>
          <label>Article<select value={articleId} onChange={(event) => setArticleId(event.target.value)}><option value="">All Articles</option>{articleOptions.map((article) => <option key={article.id} value={article.id}>{article.label}</option>)}</select></label>
        </div>
        <div className="soh-option-sets">
          
          <fieldset><legend>Use</legend><label><input type="radio" checked={useBaseUnits} onChange={() => setUseBaseUnits(true)} />Base Units</label><label><input type="radio" checked={!useBaseUnits} onChange={() => setUseBaseUnits(false)} />Units</label></fieldset>
          <fieldset className="soh-filter-set"><legend>Filter</legend><label><input type="checkbox" checked={stockState === 'positive'} onChange={(event) => setStockState(event.target.checked ? 'positive' : 'all')} />Available &gt; 0</label><label><input type="checkbox" checked={stockState === 'zero'} onChange={(event) => setStockState(event.target.checked ? 'zero' : 'all')} />Available = 0</label><label><input type="checkbox" checked={lowOnly || stockState === 'below-minimum'} onChange={(event) => { setLowOnly(event.target.checked); if (!event.target.checked && stockState === 'below-minimum') setStockState('all') }} />Stock alerts (including reconciliation)</label></fieldset>
          <fieldset><legend>Sorted by</legend><label><input type="radio" checked={sortBy === 'article'} onChange={() => setSortBy('article')} />Article</label><label><input type="radio" checked={sortBy === 'store'} onChange={() => setSortBy('store')} />Storage Location</label><label><input type="radio" checked={sortBy === 'quantity'} onChange={() => setSortBy('quantity')} />Lowest availability</label><label><input type="radio" checked={sortBy === 'value'} onChange={() => setSortBy('value')} />Stock Value</label></fieldset>
          <fieldset><legend>Valuation basis</legend><small>Recorded store weighted-average cost.</small></fieldset>
        </div>
        <footer className="soh-option-footer"><span>{isCostController ? 'Read-only inventory oversight for stores within your property.' : 'Live results only include stores assigned to your account.'}</span><button type="button" onClick={() => setOptionsOpen(false)}>Apply</button></footer>
      </div>}
    </section>

    <section className="soh-panel">
      <div className="soh-toolbar">
        <form className="soh-search" onSubmit={(event) => { event.preventDefault(); setQuery(searchDraft) }}>
          <Icon name="search" size={17} />
          <input
            aria-label="Quickly find an article or SKU"
            list="soh-article-suggestions"
            value={searchDraft}
            onChange={(event) => setSearchDraft(event.target.value)}
            placeholder="Quick find an article or SKU…"
          />
          {searchDraft && <button className="soh-search-clear" type="button" aria-label="Clear article search" onClick={() => { setQuery(''); setSearchDraft('') }}><Icon name="close" size={15} /></button>}
          <datalist id="soh-article-suggestions">
            {articleOptions.map((article) => <option key={article.id} value={article.label} />)}
          </datalist>
        </form>
        <button className="soh-filter" type="button" onClick={() => setQuery(searchDraft)}><Icon name="search" size={16} />Search</button>
        <select className="soh-store-select" aria-label="Filter by store" value={storeId} onChange={(event) => setStoreId(event.target.value)}>
          <option value="">All stores</option>
          {storeOptions.map((store) => <option key={id(store.id)} value={id(store.id)}>{id(store.name)}</option>)}
        </select>
        <select className="soh-store-select" aria-label="Filter by item group" value={category} onChange={(event) => setCategory(event.target.value)}>
          <option value="">All item groups</option>
          {categoryOptions.map((name) => <option key={name} value={name}>{name}</option>)}
        </select>
        <select className="soh-store-select" aria-label="Filter by stock position" value={stockState} onChange={(event) => setStockState(event.target.value as typeof stockState)}>
          <option value="all">All stock positions</option>
          <option value="positive">Available stock &gt; 0</option>
          <option value="zero">No available stock</option>
          <option value="below-minimum">All stock alerts</option>
          <option value="critical">Critical stock</option>
        </select>
        <button className={`soh-filter ${lowOnly ? 'active' : ''}`} aria-pressed={lowOnly} type="button" onClick={() => setLowOnly((value) => !value)}>
          <Icon name="warning" size={16} />Stock alerts only
        </button>
        <select className="soh-store-select soh-sort-select" aria-label="Sort stock results" value={sortBy} onChange={(event) => setSortBy(event.target.value as typeof sortBy)}>
          <option value="article">Sort: Article</option>
          <option value="store">Sort: Store</option>
          <option value="quantity">Sort: Lowest availability</option>
          <option value="value">Sort: Highest value</option>
        </select>
      </div>

      <div className="soh-filter-summary" role="status"><span>{loading?'Loading stock balances…':error?'Stock balances unavailable':visible.length+' matching article-store balance'+(visible.length===1?'':'s')}</span>
        {(query||searchDraft||storeId||category||majorGroup||articleId||stockState!=='all'||lowOnly||sortBy!=='article'||sortByStore||!useBaseUnits)&&<button type="button" className="soh-filter" onClick={()=>{setQuery('');setSearchDraft('');setStoreId('');setCategory('');setMajorGroup('');setArticleId('');setStockState('all');setLowOnly(false);setSortBy('article');setSortByStore(false);setUseBaseUnits(true)}}>Clear filters</button>}
      </div>
      <div className="soh-store-tabs" aria-label="Store filter">
        <button className={!storeId ? 'active' : ''} aria-pressed={!storeId} onClick={() => setStoreId('')}>All stores</button>
        {storeOptions.map((store) => <button key={id(store.id)} className={storeId === id(store.id) ? 'active' : ''} aria-pressed={storeId === id(store.id)} onClick={() => setStoreId(id(store.id))}>{id(store.name)}</button>)}
      </div>

      {loading ? <Empty icon="progress_activity" title="Loading stock balances" text="Reading posted inventory from Stores…" />
        : error ? <Empty icon="error" title="Stock balances unavailable" text="Refresh to retry before making stock decisions." />
        : !visible.length ? <Empty icon="inventory_2" title="No stock balances found" text="Try another store or filter. Accepted Receiving Clerk goods are posted immediately; legacy exceptions appear when posted." />
          : <>
            <div className="soh-table-wrap" role="region" aria-label="Stock balances table" tabIndex={0}>
              <table className="soh-table">
                <thead><tr>
                  <th scope="col">Article</th><th scope="col">Store</th><th scope="col">Unit</th><th scope="col" className="num">Physical on hand</th><th scope="col" className="num">Reserved</th><th scope="col" className="num">Quarantined</th><th scope="col" className="num soh-available">Available</th><th scope="col" className="num" title="Cumulative posted issues and transfers out; excludes pending reservations.">Issued / transferred</th><th scope="col" className="num">WAC / unit</th><th scope="col" className="num">Stock value</th><th scope="col">Status</th>
                </tr></thead>
                <tbody>{visible.map((row) => <tr key={id(row.id)} onClick={() => setSelectedId(id(row.id))}>
                  <td><button type="button" className="soh-article-link" onClick={() => setSelectedId(id(row.id))} aria-label={`View stock detail for ${id(row.item_name) || 'article'} at ${id(row.store_name) || 'store'}`}><strong>{id(row.item_name) || 'Article'}</strong></button><span>{id(row.item_sku) || '—'}{row.category_name ? ` · ${id(row.category_name)}` : ''}</span></td>
                  <td><strong>{id(row.store_name) || 'Store'}</strong><span>{id(row.branch_name)}</span></td>
                  <td>{displayUnit(row)}</td>
                  <td className="num">{displayQuantity(row,row.quantity_in_stock)}</td>
                  <td className="num">{displayQuantity(row,row.quantity_reserved)}</td>
                  <td className="num">{displayQuantity(row,row.quantity_quarantined)}</td>
                  <td className="num strong soh-available">{displayQuantity(row,row.available_quantity)}<StockLevel row={row}/></td>
                  <td className="num">{displayQuantity(row,row.issued_transferred_quantity)}</td>
                  <td className="num">{unitCost(row)}</td>
                  <td className="num value">{valuationText(row,'total_value')}</td>
                  <td><StockStatus row={row} /></td>
                </tr>)}</tbody>
                <tfoot><tr><td colSpan={9}>{inventoryValue.missing ? `Known subtotal (${inventoryValue.missing} values not recorded)` : 'Recorded value of displayed stock'}</td><td className="num">{inventoryValue.text}</td><td /></tr></tfoot>
              </table>
            </div>

            <div className="soh-mobile-list">{visible.map((row) => <button className="soh-mobile-card" key={id(row.id)} onClick={() => setSelectedId(id(row.id))}>
              <div className="soh-mobile-head"><div><strong>{id(row.item_name) || 'Article'}</strong><span>{id(row.item_sku)} · {id(row.store_name)}</span></div><StockStatus row={row} /></div>
              <div className="soh-mobile-metrics"><Metric label="Physical on hand" value={measured(row,row.quantity_in_stock)} /><Metric label="Available" value={measured(row,row.available_quantity)} /><Metric label="Reserved" value={measured(row,row.quantity_reserved)} /><Metric label="Quarantined" value={measured(row,row.quantity_quarantined)} /><Metric label="Issued / transferred" value={measured(row,row.issued_transferred_quantity)} /><Metric label="WAC / unit" value={unitCost(row)} /><Metric label="Stock value" value={valuationText(row,'total_value')} /></div>
            </button>)}</div>
          </>}
    </section>

    {selected && !loading && !error && <><button className="soh-drawer-backdrop" aria-label="Close stock details" onClick={() => setSelectedId('')} /><aside className="soh-drawer" role="dialog" aria-label="Stock balance details">
      <div className="soh-drawer-head"><div><span>Stock balance</span><h2>{id(selected.item_name)}</h2><p>{id(selected.item_sku)} · {id(selected.store_name)}</p></div><button onClick={() => setSelectedId('')} aria-label="Close"><Icon name="close" size={18} /></button></div>
      <div className="soh-drawer-grid">
        <Detail label="Physical stock on hand" value={measured(selected, selected.quantity_in_stock)} strong />
        <Detail label="Reserved for approved requests" value={measured(selected, selected.quantity_reserved)} />
        <Detail label="Quarantined (supplier returns)" value={measured(selected, selected.quantity_quarantined)} />
        <Detail label="Issued / transferred to date" value={measured(selected, selected.issued_transferred_quantity)} />
        <Detail label="Available for new requests" value={measured(selected, selected.available_quantity)} />
        <Detail label="Amount / unit" value={unitCost(selected)} />
        <Detail label="Total stock value" value={valuationText(selected,'total_value')} strong />
        <Detail label="Available value" value={valuationText(selected,'available_value')} />
        <Detail label="Reorder level" value={measured(selected,selected.reorder_level)} />
        <Detail label="Last received" value={id(selected.last_received_date) || '—'} />
        <Detail label="Last balance update" value={updatedAt(selected.last_updated)} />
        <Detail label="Cost basis" value="Recorded store weighted-average cost" />
      </div>
      <section className="soh-drawer-grid" aria-label="Reservation reconciliation"><div style={{gridColumn:"1 / -1"}}><strong>Outstanding approved allocations</strong>{Array.isArray(selected.reserved_allocations) && selected.reserved_allocations.length ? <ul>{(selected.reserved_allocations as Row[]).map((allocation,i)=><li key={i}>{id(allocation.request_number)} · {id(allocation.department)} · {measured(selected,allocation.outstanding_quantity)}</li>)}</ul> : <p>{Array.isArray(selected.reserved_allocations) ? "No outstanding approved allocations recorded." : "Reservation details unavailable."}</p>}{recordedNumber(selected.reservation_variance) !== null && recordedNumber(selected.reservation_variance)!==0 && <p role="alert" style={{color:"var(--bad)"}}>Reservation discrepancy: {recordedNumber(selected.reservation_variance)?.toLocaleString('en-UG',{maximumFractionDigits:4})} {id(selected.base_unit_name)||'base units'}. Reconcile the underlying allocations before adjusting stock.</p>}</div></section>
      <div className="soh-drawer-note"><Icon name="info" size={16} /><span>Issued / transferred is cumulative outbound movement, not currently reserved stock. Reserved and quarantined stock remain physically on hand and reduce Available quantity. Cost uses the recorded store weighted-average cost.</span></div>
    </aside></>}
  </div>
}

function Kpi({ label, value, detail, warn = false }: { label: string; value: string; detail: string; warn?: boolean }) {
  return <div className={`soh-kpi ${warn ? 'warn' : ''}`}><span>{label}</span><strong>{value}</strong><small>{detail}</small></div>
}
function Metric({ label, value }: { label: string; value: string }) { return <div><span>{label}</span><strong>{value}</strong></div> }
function Detail({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) { return <div><span>{label}</span><strong className={strong ? 'accent' : ''}>{value}</strong></div> }
function StockStatus({ row }: { row: Row }) {
  const status=stockPosition(row)
  return <span style={signalStyle(status.tone)}>{status.label}</span>
}
function StockLevel({row}:{row:Row}) {
  const a=recordedNumber(row.available_quantity),r=recordedNumber(row.reorder_level)
  if(a===null||r===null||r<=0)return null
  const status=stockPosition(row)
  return <div style={{display:'grid',gap:3,marginTop:4,minWidth:80}}><div role="meter" aria-label="Available quantity relative to reorder level" aria-valuemin={0} aria-valuemax={r} aria-valuenow={Math.min(r,Math.max(0,a))} aria-valuetext={a+' available; reorder level '+r} style={{height:4,background:'var(--border)',borderRadius:4,overflow:'hidden'}}><div style={{height:'100%',width:Math.max(0,Math.min(100,a/r*100))+'%',background:signalStyle(status.tone).color}}/></div><small style={{color:'var(--text-muted)',fontSize:10}}>Reorder: {qty(r)} base units</small></div>
}
function Empty({ icon, title, text }: { icon: string; title: string; text: string }) {
  return <div className="soh-empty"><span><Icon name={icon} size={22} /></span><strong>{title}</strong><p>{text}</p></div>
}
