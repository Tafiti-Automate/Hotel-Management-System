import { operationalStatus, signalStyle } from '../lib/operationalSignals'
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { virtualRange, VIRTUAL_ROW_HEIGHT } from '../features/shared/virtualRange'
import {
  flexRender, getCoreRowModel, getFilteredRowModel, getPaginationRowModel,
  getSortedRowModel, useReactTable,
  type ColumnDef, type PaginationState, type RowSelectionState, type SortingState,
} from '@tanstack/react-table'
import { Icon } from './Icon'
import { RowAction } from './RowAction'
import RegisterStatusFilters from './RegisterStatusFilters'
import RecordDetailDrawer from './RecordDetailDrawer'
import AxisSwitch from './AxisSwitch'
import {useApp} from '../state/AppContext'
import {defaultRegisterView,normalizeRegisterView,registerViewKey,type RegisterView} from '../features/shared/registerView'
import './shared-form-table-ux.css'
import { selectedRecords, pageRange } from '../features/shared/tableUX'

export type EnterpriseColumn<T extends { id?: string }> = {
  id: string
  label: string
  value: (record: T) => string | number | null | undefined
  render?: (record: T) => ReactNode
  numeric?: boolean
  sortable?: boolean
  width?: string
  /** Only explicitly nonessential fields may be hidden in a saved view. */
  optional?: boolean
}

export default function EnterpriseTable<T extends { id?: string }>({
  rows, columns, onOpen, onSelectionChange, emptyText = 'No records match this selection.',
  emptyTitle = 'No records found', emptyActionLabel, onEmptyAction,
  label, pageSize = 25, actions, allowVirtual = false,
}: {
  rows: T[]
  columns: EnterpriseColumn<T>[]
  onOpen?: (row: T) => void
  onSelectionChange?: (rows: T[]) => void
  emptyText?: string
  emptyTitle?: string
  emptyActionLabel?: string
  onEmptyAction?: () => void
  label: string
  pageSize?: number
  actions?: ReactNode
  allowVirtual?: boolean
}) {
  const app=useApp()
  const viewId=useId()
  const preferenceKey=registerViewKey([String(app.user.id),String(app.user.role),String(app.user.branchId||''),String(app.currentBranch||''),app.activeModule,app.route],label)
  const [inspection,setInspection]=useState<{scope:string;row:T}|null>(null)
  const inspected=inspection?.scope===preferenceKey
    ? (inspection.row.id ? rows.find(row=>row.id===inspection.row.id) : rows.find(row=>row===inspection.row))
    : undefined
  const inspect=useCallback((row:T)=>setInspection({scope:preferenceKey,row}),[preferenceKey])
  // Preserve deliberate transaction workbenches. Read-only registers get the common detail panel.
  const openRow=onOpen||(!onSelectionChange?inspect:undefined)
  const optionalSignature=JSON.stringify(columns.filter((column,index)=>column.optional&&index!==0).map(column=>column.id))
  const optionalColumns=useMemo<string[]>(()=>JSON.parse(optionalSignature),[optionalSignature])
  const [savedView,setSavedView]=useState<{key:string;view:RegisterView}>({key:'',view:defaultRegisterView})
  const [viewOpen,setViewOpen]=useState(false)
  // Changes of account/property/role never borrow the preceding view.
  useEffect(()=>{
    if(onSelectionChange){setViewOpen(false);return}
    let value:unknown
    try{value=JSON.parse(localStorage.getItem(preferenceKey)||'null')}catch{/* storage disabled */}
    setSavedView({key:preferenceKey,view:normalizeRegisterView(value,optionalColumns)})
    setViewOpen(false)
  },[preferenceKey,optionalColumns,Boolean(onSelectionChange)])
  const view=onSelectionChange||savedView.key!==preferenceKey?defaultRegisterView:normalizeRegisterView(savedView.view,optionalColumns)
  const setView=(changes:Partial<RegisterView>)=>{
    if(onSelectionChange)return
    const next=normalizeRegisterView({...view,...changes},optionalColumns)
    setSavedView({key:preferenceKey,view:next})
    try{localStorage.setItem(preferenceKey,JSON.stringify(next))}catch{/* preference still works locally */}
  }
  const columnVisibility=Object.fromEntries(view.hidden.map(id=>[id,false]))
  const [sorting, setSorting] = useState<SortingState>([])
  const [search, setSearch] = useState('')
  const [searchDraft, setSearchDraft] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const statusColumn = columns.find(column => /^(status|posting_status|fulfillment_status|payment_status|receipt_status|approval_status)$/.test(column.id))
  const recordStatuses=useMemo(()=>statusColumn?rows.map(row=>operationalStatus(statusColumn.value(row)).label):[],[rows,statusColumn])
  const statusOptions=useMemo(()=>Array.from(new Set(recordStatuses)).sort(),[recordStatuses])
  const activeStatus = !onSelectionChange && statusOptions.includes(statusFilter) ? statusFilter : ''
  const visibleRows = useMemo(() => activeStatus && statusColumn ? rows.filter(row => operationalStatus(statusColumn.value(row)).label === activeStatus) : rows, [rows, activeStatus, statusColumn])
  const [selection, setSelection] = useState<RowSelectionState>({})
  const selectionRef=useRef<RowSelectionState>({})
  const selectedCount=selectedRecords(rows,selection).length
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize })
  const [composing,setComposing]=useState(false)
  const [virtualEnabled,setVirtualEnabled]=useState(false)
  const virtual=allowVirtual&&!onSelectionChange&&virtualEnabled
  const scrollRef=useRef<HTMLDivElement>(null)
  const [scrollTop,setScrollTop]=useState(0)
  const [viewportHeight,setViewportHeight]=useState(440)
  const pendingFocus=useRef<string|null>(null)
  // Transaction selection tables retain deliberate search/confirmation semantics.
  const automaticSearch=!onSelectionChange
  useEffect(()=>{
    if(!automaticSearch||composing||searchDraft===search)return
    const timer=window.setTimeout(()=>{
      setSearch(searchDraft);setPagination(current=>({...current,pageIndex:0}))
    },250)
    return ()=>window.clearTimeout(timer)
  },[automaticSearch,composing,searchDraft,search])
  const definitions = useMemo<ColumnDef<T>[]>(() => [
    ...(onSelectionChange ? [{
      id: '_select', header: ({ table }) => <input aria-label="Select all visible rows" type="checkbox"
        checked={table.getIsAllPageRowsSelected()} onChange={table.getToggleAllPageRowsSelectedHandler()} />,
      cell: ({ row }) => <input aria-label={'Select row ' + row.id} type="checkbox"
        checked={row.getIsSelected()} disabled={!row.getCanSelect()} onChange={row.getToggleSelectedHandler()} />,
      enableSorting: false,
      enableGlobalFilter: false,
    } satisfies ColumnDef<T>] : []),
    ...columns.map((column): ColumnDef<T> => ({
      id: column.id,
      accessorFn: column.value,
      header: column.label,
      cell: ({ row, getValue }) => column.render
        ? column.render(row.original)
        : /^(status|posting_status|fulfillment_status|payment_status|receipt_status|approval_status)$/.test(column.id)
          ? <span style={signalStyle(operationalStatus(getValue()).tone)}>{operationalStatus(getValue()).label}</span>
          : String(getValue() ?? '—'),
      enableSorting: column.sortable !== false,
    })),
    ...(!onSelectionChange?[{
      id:'_open',header:'Action',enableSorting:false,enableGlobalFilter:false,
      cell:({row})=><span className="axis-enterprise-row-actions">
        <RowAction icon="visibility" label={'Inspect '+label+' record '+row.id} onClick={()=>inspect(row.original)}/>
        {onOpen&&<RowAction icon="chevron_right" label={'Open '+label+' record '+row.id} onClick={()=>onOpen(row.original)}/>}
      </span>,
    } satisfies ColumnDef<T>]:[]),
  ], [columns, onSelectionChange,onOpen,inspect,label])
  const table = useReactTable({
    data: visibleRows, columns: definitions,
    getRowId: (row, index) => String(row.id || index),
    state: { sorting, globalFilter: search, rowSelection: selection, pagination, columnVisibility },
    enableRowSelection:row=>Boolean(row.original.id),
    onSortingChange: setSorting,
    onGlobalFilterChange: setSearch,
    onPaginationChange: setPagination,
    onRowSelectionChange: (change) => {
      const next = typeof change==='function'?change(selectionRef.current):change
      selectionRef.current=next;setSelection(next)
      if(onSelectionChange)onSelectionChange(selectedRecords(rows,next))
    },
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    globalFilterFn: 'includesString',
    autoResetPageIndex: true,
  })

  const pageRows=table.getRowModel().rows
  const range=virtual?virtualRange(pageRows.length,scrollTop,viewportHeight):{start:0,end:pageRows.length,top:0,bottom:0}
  const renderedRows=pageRows.slice(range.start,range.end)
  useLayoutEffect(()=>{
    const el=scrollRef.current
    if(!el)return
    el.scrollTop=0;setScrollTop(0);pendingFocus.current=null
  },[virtual,pagination.pageIndex,pagination.pageSize,search,activeStatus,sorting])
  useLayoutEffect(()=>{
    const el=scrollRef.current
    if(!virtual||!el)return
    const resize=()=>setViewportHeight(el.clientHeight)
    resize();const observer=new ResizeObserver(resize);observer.observe(el)
    return ()=>observer.disconnect()
  },[virtual])
  useLayoutEffect(()=>{
    if(!pendingFocus.current)return
    const target=Array.from(scrollRef.current?.querySelectorAll<HTMLElement>('[data-axis-row-id]')||[]).find(el=>el.dataset.axisRowId===pendingFocus.current)
    if(target){target.focus({preventScroll:true});pendingFocus.current=null}
  },[range.start,range.end,pageRows])
  const toggleVirtual=()=>{
    setVirtualEnabled(!virtual)
    setPagination({pageIndex:0,pageSize:virtual?pageSize:250})
  }
  const filteredCount=table.getFilteredRowModel().rows.length
  const clearFilters=()=>{setSearch('');setSearchDraft('');setStatusFilter('');setPagination(current=>({...current,pageIndex:0}))}
  const {first:firstRow,last:lastRow}=pageRange(filteredCount,pagination.pageIndex,pagination.pageSize)
  return <section className="mc-dense-panel axis-table-ux" aria-label={label} data-view-compact={view.compact&&!virtual} data-view-pinned={view.pinFirst&&!onSelectionChange}>
    <div className="mc-dense-toolbar tw:flex tw:items-center tw:justify-between tw:gap-3 tw:flex-wrap">
      <div className="axis-table-search-tools"><div className="mc-search-wrap"><Icon name="search" size={15}/><input
        aria-label={'Search ' + label} value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)}
        onCompositionStart={()=>setComposing(true)} onCompositionEnd={()=>setComposing(false)}
        onKeyDown={event=>{if(event.key==='Enter'&&!event.nativeEvent.isComposing&&!composing){event.preventDefault();setSearch(searchDraft);setPagination(current=>({...current,pageIndex:0}))}}}
        placeholder={'Find ' + label.toLowerCase() + '…'} /></div>
        <button type="button" className="mc-action" onClick={()=>{setSearch(searchDraft);setPagination(current=>({...current,pageIndex:0}))}}>Search</button>
        {(search || searchDraft || activeStatus) && <button type="button" className="mc-action" onClick={clearFilters}>Clear filters</button>}
      </div>
      <div className="mc-toolbar-end">{!onSelectionChange && statusOptions.length > 1 && <label style={{display:'inline-flex',alignItems:'center',gap:6}}>Status <select aria-label={'Filter ' + label + ' by status'} value={activeStatus} onChange={event=>{setStatusFilter(event.target.value);setPagination(current=>({...current,pageIndex:0}))}}><option value="">All statuses</option>{statusOptions.map(status=><option key={status} value={status}>{status}</option>)}</select></label>}{!onSelectionChange&&<button type="button" className="mc-action axis-table-view-toggle" aria-expanded={viewOpen} aria-controls={viewOpen?viewId:undefined} onClick={()=>setViewOpen(open=>!open)}><Icon name="tune" size={15}/> View{view.hidden.length>0?' · '+view.hidden.length+' hidden':''}</button>}{actions}{onSelectionChange&&selectedCount>0&&<span className="axis-selection-badge" role="status">{selectedCount} selected</span>}{onSelectionChange&&selectedCount>0&&<button type="button" className="mc-action" onClick={()=>{selectionRef.current={};setSelection({});onSelectionChange([])}}>Clear selection</button>}{allowVirtual&&!onSelectionChange&&<button type="button" className="mc-action" aria-pressed={virtual} onClick={toggleVirtual}>{virtual?'Standard pages':'Compact scrolling'}</button>}<span className="mc-count" role="status" aria-live="polite">{automaticSearch&&searchDraft!==search&&!composing?'Filtering…':filteredCount.toLocaleString()+' of '+rows.length.toLocaleString()+' records'}</span>
        {openRow && <span className="mc-key-hint">↑ ↓ Navigate · Enter Open</span>}</div>
    </div>
    {!onSelectionChange&&<RegisterStatusFilters statuses={recordStatuses} total={rows.length} active={activeStatus} onChange={value=>{setStatusFilter(value);setPagination(current=>({...current,pageIndex:0}))}}/>}
    {viewOpen&&!onSelectionChange&&<div className="axis-table-view" id={viewId} aria-label={label+' display settings'}>
      <AxisSwitch label="Compact rows" checked={view.compact} disabled={virtual} onChange={compact=>setView({compact})}/>
      <AxisSwitch label="Pin first column" checked={view.pinFirst} onChange={pinFirst=>setView({pinFirst})}/>
      {optionalColumns.length>0&&<fieldset className="axis-table-columns"><legend>Additional columns</legend>{columns.filter(c=>optionalColumns.includes(c.id)).map(c=><label key={c.id}><input type="checkbox" checked={!view.hidden.includes(c.id)} onChange={e=>setView({hidden:e.target.checked?view.hidden.filter(id=>id!==c.id):[...view.hidden,c.id]})}/>{c.label}</label>)}</fieldset>}
      <button type="button" className="mc-action" onClick={()=>setView(defaultRegisterView)}>Reset view</button>
    </div>}
    <div ref={scrollRef} className={`mc-dense-scroll${virtual?' axis-virtual-scroll':''}`} onScroll={virtual?event=>setScrollTop(event.currentTarget.scrollTop):undefined} tabIndex={0} aria-label={label+' scrollable records'}><table className="mc-dense-table" aria-rowcount={virtual?pageRows.length+1:undefined}>
      <thead>{table.getHeaderGroups().map((group) => <tr key={group.id}>{group.headers.map((header) => <th
        key={header.id} scope="col" className={columns.find(col => col.id === header.column.id)?.numeric ? 'mc-num' : undefined}
        style={{width: columns.find(col => col.id === header.column.id)?.width,
          ...(columns.find(col => col.id === header.column.id)?.numeric ? {textAlign:'right',fontVariantNumeric:'tabular-nums'} : {})}}
        aria-sort={header.column.getIsSorted() === 'asc' ? 'ascending' : header.column.getIsSorted() === 'desc' ? 'descending' : 'none'}>
        {header.column.getCanSort() ? <button type="button" onClick={header.column.getToggleSortingHandler()}
          className="mc-sort-head" style={columns.find(col => col.id === header.column.id)?.numeric ? {justifyContent:'flex-end',width:'100%',textAlign:'right'} : undefined}>{flexRender(header.column.columnDef.header, header.getContext())}
          {header.column.getIsSorted() ? <Icon name={header.column.getIsSorted() === 'asc' ? 'arrow_upward' : 'arrow_downward'} size={12} /> : null}
        </button> : flexRender(header.column.columnDef.header, header.getContext())}
      </th>)}</tr>)}</thead>
      <tbody>{virtual&&range.top>0&&<tr aria-hidden="true" className="axis-virtual-spacer"><td colSpan={Math.max(1,table.getVisibleLeafColumns().length)} style={{height:range.top}}/></tr>}{renderedRows.map((row,index) => <tr key={row.id} data-axis-row-id={row.id} data-openable={Boolean(openRow)} aria-rowindex={virtual?range.start+index+2:undefined} className={virtual?'axis-virtual-row':row.getIsSelected()?'mc-row-selected':''}
        tabIndex={openRow ? 0 : -1}
        onClick={(event) => { if (openRow && !(event.target as HTMLElement).closest('button,input,select,a,textarea,label,[role="button"]')) openRow(row.original) }}
        onKeyDown={(event) => {
          if (event.target !== event.currentTarget) return
          if (event.key === 'Enter' && openRow) { event.preventDefault(); openRow(row.original) }
          if (openRow && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
            event.preventDefault()
            if(virtual){
              const next=range.start+index+(event.key==='ArrowDown'?1:-1)
              if(next<0||next>=pageRows.length)return
              const id=pageRows[next].id
              const el=scrollRef.current
              const target=Array.from(el?.querySelectorAll<HTMLElement>('[data-axis-row-id]')||[]).find(node=>node.dataset.axisRowId===id)
              if(target){target.focus();return}
              if(el){pendingFocus.current=id;el.scrollTop=Math.max(0,next*VIRTUAL_ROW_HEIGHT-2*VIRTUAL_ROW_HEIGHT);setScrollTop(el.scrollTop)}
            }else{
              const sibling=event.key==='ArrowDown'?event.currentTarget.nextElementSibling:event.currentTarget.previousElementSibling
              if(sibling instanceof HTMLElement)sibling.focus()
            }
          }
        }}>
        {row.getVisibleCells().map((cell) => <td key={cell.id} className={columns.find((col) => col.id === cell.column.id)?.numeric ? 'mc-num' : ''}
          style={columns.find(col => col.id === cell.column.id)?.numeric ? {textAlign:'right',fontVariantNumeric:'tabular-nums',whiteSpace:'nowrap'} : undefined}>
          {virtual?<div className="axis-virtual-cell" title={String(cell.getValue()??'')}>{flexRender(cell.column.columnDef.cell,cell.getContext())}</div>:flexRender(cell.column.columnDef.cell,cell.getContext())}
        </td>)}
      </tr>)}
      {virtual&&range.bottom>0&&<tr aria-hidden="true" className="axis-virtual-spacer"><td colSpan={Math.max(1,table.getVisibleLeafColumns().length)} style={{height:range.bottom}}/></tr>}
      {!pageRows.length && <tr><td colSpan={Math.max(1,table.getVisibleLeafColumns().length)}><div className="mc-no-records">
        <span className="mc-empty-icon"><Icon name={search ? 'search_off' : 'inbox'} size={22} /></span>
        <strong>{search || activeStatus ? 'No matching records' : emptyTitle}</strong>
        <p>{search || activeStatus ? 'Try another search term or clear the current filters.' : emptyText}</p>
        {(search || activeStatus || onEmptyAction) && <button type="button" className="mc-action mc-action-primary" onClick={() => {
          if (search || activeStatus) clearFilters()
          else onEmptyAction?.()
        }}>{search || activeStatus ? 'Clear filters' : emptyActionLabel || 'Refresh records'}</button>}
      </div></td></tr>}
      </tbody>
    </table></div>
    <footer className="mc-table-footer">
      <span>{firstRow.toLocaleString()}–{lastRow.toLocaleString()} of {filteredCount.toLocaleString()} · Page {table.getState().pagination.pageIndex + 1} of {Math.max(1, table.getPageCount())}</span>
      <div className="mc-toolbar-end">
        <label>Rows <select aria-label="Rows per page" value={pagination.pageSize} onChange={event => table.setPageSize(Number(event.target.value))}>
          {(virtual?[100,250,500]:[10,25,50,100]).map(value => <option key={value} value={value}>{value}</option>)}</select></label>
        <button type="button" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()} aria-label="Previous page"><Icon name="chevron_left" size={17}/></button>
        <button type="button" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()} aria-label="Next page"><Icon name="chevron_right" size={17}/></button>
      </div>
    </footer>
    {inspected&&!onSelectionChange&&<RecordDetailDrawer title={label} subtitle={String(columns[0]?.value(inspected)??'Record')}
      record={Object.fromEntries(columns.map(column=>[column.id,column.value(inspected)]))}
      preferredKeys={columns.map(column=>column.id)}
      labels={Object.fromEntries(columns.map(column=>[column.id,column.label]))}
      onClose={()=>setInspection(null)}/>}
  </section>
}
