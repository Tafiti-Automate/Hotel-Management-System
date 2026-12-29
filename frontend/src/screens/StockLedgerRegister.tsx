import { RowAction } from '../components/RowAction'
import {useEffect,useState} from 'react'
import {useHistoryStores} from '../features/shared/useHistoryStores'
import {Icon} from '../components/Icon'
import RecordDetailDrawer from '../components/RecordDetailDrawer'
import {errorMessage,getSessionGeneration,readBackendPayload} from '../lib/api'
import {workspaceScope} from '../features/shared/registerContinuity'
import {parseLedgerPage} from '../features/shared/ledgerPage'
import {useApp} from '../state/AppContext'
import type {Row} from '../lib/data'

const text=(v:unknown)=>String(v??'')
export default function StockLedgerRegister(){
 const app=useApp()
 const branchId=text(app.data.branches.find(row=>text(row.name)===app.currentBranch)?.id||(!app.currentBranch?app.user.branchId:''))
 return <LedgerRegister key={workspaceScope(getSessionGeneration(),app.user,app.currentBranch,'ledgers:'+branchId)} branchId={branchId}/>
}
function LedgerRegister({branchId}:{branchId:string}){
 const [search,setSearch]=useState(''),[query,setQuery]=useState(''),[store,setStore]=useState('')
 const [page,setPage]=useState(1),[revision,setRevision]=useState(0),[loading,setLoading]=useState(true)
 const [error,setError]=useState(''),[result,setResult]=useState<ReturnType<typeof parseLedgerPage<Row>>|null>(null)
 const [selected,setSelected]=useState<Row|null>(null)
 useEffect(()=>{
  const timeout=window.setTimeout(()=>{setQuery(search.trim());setPage(1)},250)
  return ()=>window.clearTimeout(timeout)
 },[search])
 useEffect(()=>{
  if(!branchId){setLoading(false);setResult(null);return}
  let current=true
  setLoading(true);setError('');setResult(null);setSelected(null)
  const params=new URLSearchParams({'store__branch':branchId,ordering:'-created_at,-id',page:String(page)})
  if(query)params.set('search',query)
  if(store)params.set('store',store)
  void readBackendPayload<unknown>('stock-ledger?'+params.toString()).then(value=>{if(current)setResult(parseLedgerPage<Row>(value))})
   .catch(e=>{if(current)setError(errorMessage(e))}).finally(()=>{if(current)setLoading(false)})
  return ()=>{current=false}
 },[branchId,page,query,store,revision])
 const pending=loading||search.trim()!==query
 const {stores,storeError}=useHistoryStores(branchId,revision)
 return <section className="enterprise-workspace">
  <div className="mc-dense-panel">
   <div className="mc-panel-title"><span>Stock ledger</span><button className="mc-action" type="button" disabled={pending||!branchId} onClick={()=>{setPage(1);setRevision(n=>n+1)}}><Icon name="refresh" size={16}/>Refresh</button></div>
   <div className="axis-register-search"><label><Icon name="search" size={16}/><input aria-label="Search stock ledger" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Article, store or reference"/></label><label>Store<select value={store} onChange={e=>{setStore(e.target.value);setPage(1)}}><option value="">All authorized stores in property</option>{[...stores].map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label></div>
   {storeError&&<p role="status" className="mc-empty-state">Store filter unavailable. Search by store name instead. {storeError}</p>}
   {!branchId?<p className="mc-empty-state">Select an authorized property before loading stock movements.</p>:pending?<p role="status" className="mc-empty-state">Retrieving stock movements…</p>:error?<div role="alert" className="mc-empty-state">{error}<button className="mc-action" type="button" onClick={()=>{setPage(1);setRevision(n=>n+1)}}>Retry from first page</button></div>:result&&<>
    <div className="mc-dense-scroll axis-ledger-table"><table className="mc-dense-table"><thead><tr>{['Date','Article','Store','Reference','In','Out','Net movement','Details'].map(label=><th scope="col" key={label}>{label}</th>)}</tr></thead><tbody>{result.results.map(row=><tr key={text(row.id)}><td>{text(row.accounting_date||row.created_at).slice(0,10)}</td><td>{text(row.item_name)||text(row.item)}</td><td>{text(row.store_name)||text(row.store)}</td><td>{text(row.reference_type).replace(/_/g,' ')} · {text(row.reference_id)}</td><td className="axis-amount-cell">{text(row.quantity_in)}</td><td className="axis-amount-cell">{text(row.quantity_out)}</td><td className="axis-amount-cell">{text(row.net_quantity)}</td><td><RowAction icon="visibility" label={`View stock movement ${text(row.reference_id)}`} onClick={()=>setSelected(row)}/></td></tr>)}</tbody></table></div>
    {!result.results.length&&<p className="mc-empty-state">No stock movements match this query.</p>}
    <div className="axis-register-pager"><span role="status">{result.count.toLocaleString()} matching movements · Page {page}</span><div><button className="mc-action" disabled={!result.hasPrevious} onClick={()=>setPage(p=>Math.max(1,p-1))}>Previous</button><button className="mc-action" disabled={!result.hasNext} onClick={()=>setPage(p=>p+1)}>Next</button></div></div>
   </>}
   <p className="mc-empty-state">Showing one server page at a time. Quantities are individual movements, not cumulative inventory balances. Use the authorized stock reports for complete period totals.</p>
  </div>
  {selected&&!pending&&<RecordDetailDrawer title="Stock movement" record={selected} onClose={()=>setSelected(null)}/>}
 </section>
}
