import {useEffect,useRef,useState} from 'react'
import {Icon} from '../components/Icon'
import RecordDetailDrawer from '../components/RecordDetailDrawer'
import {errorMessage,getSessionGeneration,readBackendPayload,readBackendRecords} from '../lib/api'
import {workspaceScope} from '../features/shared/registerContinuity'
import {parseLedgerPage} from '../features/shared/ledgerPage'
import {useHistoryStores} from '../features/shared/useHistoryStores'
import {batchQuery,batchStatus,batchCsv} from '../features/shared/batchRegister'
import {useApp} from '../state/AppContext'
import type {Row} from '../lib/data'
const text=(v:unknown)=>String(v??'')
export default function InventoryBatchRegister(){
 const app=useApp()
 const branchId=text(app.data.branches.find(row=>text(row.name)===app.currentBranch)?.id||(!app.currentBranch?app.user.branchId:''))
 return <BatchRegister key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'batches:'+branchId)} branchId={branchId}/>
}
function BatchRegister({branchId}:{branchId:string}){
 const app=useApp()
 const [search,setSearch]=useState(''),[query,setQuery]=useState(''),[store,setStore]=useState('')
 const [from,setFrom]=useState(''),[to,setTo]=useState('')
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
 return <section className="enterprise-workspace">
  <div className="mc-dense-panel">
   <div className="mc-panel-title"><span>Inventory batches</span><div style={{display:'flex',gap:8,flexWrap:'wrap'}}><button type="button" className="mc-action" disabled={pending||exporting||!branchId} onClick={()=>{setPage(1);setRevision(n=>n+1)}}><Icon name="refresh" size={16}/>Refresh</button><button type="button" className="mc-action" disabled={pending||exporting||!result||result.count>2000} onClick={()=>void exportFiltered()}><Icon name="download" size={16}/>{exporting?'Exporting…':'Export filtered CSV'}</button></div></div>
   <div className="axis-register-search"><label><Icon name="search" size={16}/><input aria-label="Search inventory batches" placeholder="Batch, article, SKU or store" value={search} disabled={exporting} onChange={e=>setSearch(e.target.value)}/></label><label>Store<select value={store} disabled={exporting} onChange={e=>{setStore(e.target.value);setPage(1)}}><option value="">All authorized stores in property</option>{[...stores].map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label></div>
   <div className="axis-register-search"><label>Expiry from<input type="date" value={from} disabled={exporting} onChange={e=>{setFrom(e.target.value);setPage(1)}}/></label><label>Expiry to<input type="date" value={to} disabled={exporting} onChange={e=>{setTo(e.target.value);setPage(1)}}/></label></div>
   {storeError&&<p role="status" className="mc-empty-state">Store filter unavailable. Search by store name instead. {storeError}</p>}
   {exportError&&<p role="alert">{exportError}</p>}
   {!branchId?<p className="mc-empty-state">Select an authorized property.</p>:!validDates?<p role="alert">Expiry end date must not precede the start date.</p>:pending?<p role="status" className="mc-empty-state">Retrieving inventory batches…</p>:error?<p role="alert" className="mc-empty-state">{error}</p>:result&&<>
   <div className="mc-dense-scroll axis-ledger-table"><table className="mc-dense-table"><thead><tr>{['Batch','Article','Store','Remaining','Expiry','Status','Details'].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead><tbody>{result.results.map(row=><tr key={text(row.id)}><td>{text(row.batch_number)||text(row.id)}</td><td>{text(row.item_name)||text(row.item)} <small>{text(row.item_sku)}</small></td><td>{text(row.store_name)||text(row.store)}</td><td className="axis-amount-cell">{text(row.remaining_quantity)||'—'}</td><td>{text(row.expiry_date)||'—'}</td><td>{batchStatus(row)}</td><td><button type="button" className="mc-action" onClick={()=>setSelected(row)}>View</button></td></tr>)}</tbody></table></div>
   {!result.results.length&&<p className="mc-empty-state">No batches match this query.</p>}
   <div className="axis-register-pager"><span role="status">{result.count.toLocaleString()} matching batches · Page {page}</span><div><button className="mc-action" disabled={exporting||!result.hasPrevious} onClick={()=>setPage(p=>Math.max(1,p-1))}>Previous</button><button className="mc-action" disabled={exporting||!result.hasNext} onClick={()=>setPage(p=>p+1)}>Next</button></div></div>
   {result.count>2000&&<p className="mc-empty-state">Narrow the filters to export at most 2,000 matching rows.</p>}
   </>}
   <p className="mc-empty-state">Server-paginated batch register. For expiry analysis and totals, open the authorized stock aging report. <button type="button" className="mc-action" onClick={()=>app.openReport('aging')}>Stock aging report</button></p>
  </div>
  {selected&&!pending&&<RecordDetailDrawer title="Inventory batch" record={selected} onClose={()=>setSelected(null)}/>}
 </section>
}
