import { RowAction } from '../components/RowAction'
import {useEffect,useRef,useState} from 'react'
import {Icon} from '../components/Icon'
import RecordDetailDrawer from '../components/RecordDetailDrawer'
import {errorMessage,getSessionGeneration,readBackendPayload,readBackendRecords} from '../lib/api'
import {workspaceScope} from '../features/shared/registerContinuity'
import {parseLedgerPage} from '../features/shared/ledgerPage'
import {useHistoryStores} from '../features/shared/useHistoryStores'
import {batchQuery,batchStatus,batchCsv,batchExpiryRange,type ExpiryShortcut} from '../features/shared/batchRegister'
import {quantityText} from '../features/shared/stockVisibility'
import {canAccessRoute, canViewReport} from '../lib/access'
import {signalStyle} from '../lib/operationalSignals'
import './inventory-batches-visibility.css'
import {useApp} from '../state/AppContext'
import type {Row} from '../lib/data'
const text=(v:unknown)=>String(v??'')
export default function InventoryBatchRegister(){
 const app=useApp()
 const branchId=text(app.currentBranch===app.user.branchName||!app.currentBranch ? app.user.branchId : app.data.branches.find(row=>text(row.name)===app.currentBranch)?.id)
 return <BatchRegister key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'batches:'+branchId)} branchId={branchId}/>
}
function BatchRegister({branchId}:{branchId:string}){
 const app=useApp()
 const [search,setSearch]=useState(''),[query,setQuery]=useState(''),[store,setStore]=useState('')
 const [from,setFrom]=useState(''),[to,setTo]=useState('')
 const [shortcut,setShortcut]=useState<ExpiryShortcut|'custom'>('all')
 const [page,setPage]=useState(1),[revision,setRevision]=useState(0)
 const [loading,setLoading]=useState(true),[error,setError]=useState('')
 const [result,setResult]=useState<ReturnType<typeof parseLedgerPage<Row>>|null>(null)
 const [selected,setSelected]=useState<Row|null>(null)
 const [exporting,setExporting]=useState(false),[exportError,setExportError]=useState('')
 const exportLock=useRef(false),mounted=useRef(true)
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[])
 const {stores,storeError}=useHistoryStores(branchId,revision)
 const validDates=!from||!to||from<=to
 const params=batchQuery({branchId,query,store,from,to,page})
 useEffect(()=>{
  const timer=window.setTimeout(()=>{setQuery(search.trim());setPage(1)},250)
  return ()=>window.clearTimeout(timer)
 },[search])
 useEffect(()=>{
  let active=true
  setSelected(null);setResult(null);setError('')
  if(!branchId||!validDates){setLoading(false);return}
  setLoading(true)
  void readBackendPayload<unknown>('inventory-batches?'+params).then(value=>{if(active)setResult(parseLedgerPage<Row>(value))})
  .catch(e=>{if(active)setError(errorMessage(e))}).finally(()=>{if(active)setLoading(false)})
  return ()=>{active=false}
 },[params,revision,branchId,validDates])
 const pending=loading||search.trim()!==query
 const pageAlertCount = result?.results.filter(row=>['Expired','Expires today','Expiring','No expiry recorded','Expiry unavailable'].includes(batchStatus(row))).length
 function applyExpiryFilter(choice:ExpiryShortcut){
  const dates=batchExpiryRange(choice)
  setShortcut(choice);setFrom(dates.from);setTo(dates.to);setPage(1)
 }
 async function exportFiltered(){
  if(exportLock.current||pending||!result||!branchId)return
  exportLock.current=true;setExporting(true);setExportError('')
  const generation=getSessionGeneration()
  try{
   // Full export is explicit, bounded and never silently returns a page.
   const rows=await readBackendRecords('inventory-batches?'+batchQuery({branchId,query,store,from,to,page:1,pageSize:100}))
   if(rows.length!==result.count)throw new Error('The matching count changed. Refresh and retry the export.')
   if(!mounted.current||generation!==getSessionGeneration())return
   const url=URL.createObjectURL(new Blob([batchCsv(rows)],{type:'text/csv;charset=utf-8'}))
   const anchor=document.createElement('a');anchor.href=url;anchor.download='inventory-batches.csv';anchor.click()
   setTimeout(()=>URL.revokeObjectURL(url),1000)
  }catch(e){if(mounted.current)setExportError(errorMessage(e))}
  finally{exportLock.current=false;if(mounted.current)setExporting(false)}
 }
 return <section className="enterprise-workspace axis-batch-visibility">
  <header className="axis-batch-heading"><Icon name="inventory_2" size={24}/><div><h1>Inventory batches and expiry</h1><p>Review remaining batch quantities in their original base units, by authorized store.</p></div></header>
  <p className="axis-batch-guide"><strong>Expiry is advisory.</strong> Review expired or soon-expiring goods before issuing them; this register does not post waste, quarantine or change Stock on Hand. Date filters include depleted batches, marked separately.</p>
  <div className="mc-dense-panel">
   <div className="mc-panel-title"><span>Inventory batches</span><div style={{display:'flex',gap:8,flexWrap:'wrap'}}><button type="button" className="mc-action" disabled={pending||exporting||!branchId} onClick={()=>{setPage(1);setRevision(n=>n+1)}}><Icon name="refresh" size={16}/>Refresh</button><button type="button" className="mc-action" disabled={pending||exporting||!result||result.count>2000} onClick={()=>void exportFiltered()}><Icon name="download" size={16}/>{exporting?'Exporting…':'Export filtered CSV'}</button></div></div>
   <div className="axis-register-search"><label><Icon name="search" size={16}/><input aria-label="Search inventory batches" placeholder="Batch, article, SKU or store" value={search} disabled={exporting} onChange={e=>setSearch(e.target.value)}/></label><label>Store<select value={store} disabled={exporting} onChange={e=>{setStore(e.target.value);setPage(1)}}><option value="">All authorized stores in property</option>{[...stores].map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label></div>
   <div className="axis-batch-quick" role="group" aria-label="Quick expiry date filters">
    {([['all','All expiry dates'],['expired','Expired dates'],['today','Expires today'],['upcoming','Next 90 days']] as const).map(([choice,label])=><button key={choice} type="button" className="mc-action" aria-pressed={shortcut===choice} disabled={exporting} onClick={()=>applyExpiryFilter(choice)}>{label}</button>)}
   </div>
   <div className="axis-register-search"><label>Expiry from<input type="date" value={from} disabled={exporting} onChange={e=>{setShortcut('custom');setFrom(e.target.value);setPage(1)}}/></label><label>Expiry to<input type="date" value={to} disabled={exporting} onChange={e=>{setShortcut('custom');setTo(e.target.value);setPage(1)}}/></label></div>
   {storeError&&<p role="status" className="mc-empty-state">Store filter unavailable. Search by store name instead. {storeError}</p>}
   {exportError&&<p role="alert">{exportError}</p>}
   {!branchId?<p className="mc-empty-state">Select an authorized property.</p>:!validDates?<p role="alert">Expiry end date must not precede the start date.</p>:pending?<p role="status" className="mc-empty-state">Retrieving inventory batches…</p>:error?<p role="alert" className="mc-empty-state">{error}</p>:result&&<>
   <p role="status" className="axis-batch-guide">{pageAlertCount} expiry or missing-date alerts <strong>on this page</strong> · {result.results.length} batch records shown. No quantities are added across articles.</p>
   <div className="mc-dense-scroll axis-ledger-table axis-batch-table"><table className="mc-dense-table"><thead><tr>{['Batch','Article','Store','Base unit','Original quantity','Remaining quantity','Expiry','Status','Details'].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead><tbody>{result.results.map(row=><tr key={text(row.id)}><td>{text(row.batch_number)||text(row.id)}</td><td>{text(row.item_name)||text(row.item)} <small>{text(row.item_sku)}</small></td><td>{text(row.store_name)||text(row.store)}</td><td>{text(row.base_unit_name)||'Not recorded'}</td><td className="axis-amount-cell">{quantityText(row.quantity)}</td><td className="axis-amount-cell">{quantityText(row.remaining_quantity)}</td><td>{text(row.expiry_date)||'Not recorded'}</td><td><BatchStatus row={row}/></td><td><RowAction icon="visibility" label={`View batch ${text(row.batch_number)||text(row.id)}`} onClick={()=>setSelected(row)}/></td></tr>)}</tbody></table></div>
   <div className="axis-batch-mobile">{result.results.map(row=><article key={text(row.id)} className="axis-batch-card"><header><div><strong>{text(row.item_name)||text(row.item)}</strong><small>{text(row.batch_number)||text(row.id)} · {text(row.store_name)||text(row.store)}</small></div><BatchStatus row={row}/></header><dl><div><dt>Base unit</dt><dd>{text(row.base_unit_name)||'Not recorded'}</dd></div><div><dt>Remaining quantity</dt><dd>{quantityText(row.remaining_quantity)}</dd></div><div><dt>Original quantity</dt><dd>{quantityText(row.quantity)}</dd></div><div><dt>Expiry date</dt><dd>{text(row.expiry_date)||'Not recorded'}</dd></div></dl><button type="button" className="mc-action" aria-label={`View batch ${text(row.batch_number)||text(row.id)}`} onClick={()=>setSelected(row)}>View batch</button></article>)}</div>
   {!result.results.length&&<p className="mc-empty-state">No batches match this query.</p>}
   <div className="axis-register-pager"><span role="status">{result.count.toLocaleString()} matching batches · Page {page}</span><div><button className="mc-action" disabled={exporting||!result.hasPrevious} onClick={()=>setPage(p=>Math.max(1,p-1))}>Previous</button><button className="mc-action" disabled={exporting||!result.hasNext} onClick={()=>setPage(p=>p+1)}>Next</button></div></div>
   {result.count>2000&&<p className="mc-empty-state">Narrow the filters to export at most 2,000 matching rows.</p>}
   </>}
   <p className="mc-empty-state">Server-paginated batch register. {canAccessRoute(app.user,'reportview')&&canViewReport(app.user,'aging')&&<>For wider expiry analysis, open the authorized <button type="button" className="mc-action" onClick={()=>app.openReport('aging')}>Stock aging report</button>.</>}</p>
  </div>
  {selected&&!pending&&<RecordDetailDrawer title="Inventory batch" record={selected} onClose={()=>setSelected(null)}/>}
 </section>
}

function BatchStatus({row}:{row:Row}){
 const status=batchStatus(row)
 const tone=status==='Expired'?'danger':status==='Expires today'||status==='Expiring'?'pending':status==='Fresh'?'good':status==='Depleted'?'neutral':'attention'
 return <span style={signalStyle(tone)}>{status}</span>
}
