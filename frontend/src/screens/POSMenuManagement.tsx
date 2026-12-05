import { useState } from 'react'
import { readBackendPayload, createBackendRecord, errorMessage } from '../lib/api'
import type { Row } from '../lib/data'
import { useApp } from '../state/AppContext'

const show=(v:unknown)=>String(v??'')
const endpoint='hospitality-menu-management'
const fields=['category','description','hidden','selling_price'] as const
export default function POSMenuManagement(){
 const app=useApp()
 const canEdit=app.user.permissions.includes('materials_control.change_recipe')
 const [outlet,setOutlet]=useState('')
 const [search,setSearch]=useState('')
 const [category,setCategory]=useState('')
 const [status,setStatus]=useState('')
 const [data,setData]=useState<Record<string,Row[]>>({})
 const [detail,setDetail]=useState<Record<string,Row[]>>({})
 const [form,setForm]=useState({category:'',description:'',hidden:false,selling_price:'',reason:''})
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 const [loaded,setLoaded]=useState(false)
 const [page,setPage]=useState(0)
 const item=detail.item?.[0]
 const load=async()=>{
  setBusy(true);setError('');setNotice('');setLoaded(false);setDetail({});setPage(0)
  try{const q=new URLSearchParams({outlet,search});setData(await readBackendPayload(endpoint+'?'+q.toString()));setLoaded(true)}catch(e){setError(errorMessage(e))}finally{setBusy(false)}
 }
 const getDetail=async(id:string)=>{
  setBusy(true);setError('');setNotice('');setDetail({})
  try{const result=await readBackendPayload(endpoint+'/'+encodeURIComponent(id)+'/details');setDetail(result);const row=result.item[0];setForm({category:show(row.category),description:show(row.description),hidden:row.hidden===true,selling_price:show(row.selling_price),reason:''})}catch(e){setError(errorMessage(e))}finally{setBusy(false)}
 }
 const save=async()=>{
  if(!item||busy||!canEdit)return
  if(!window.confirm('Save the selected menu changes? New orders will use the new price; existing order snapshots remain unchanged.'))return
  setBusy(true);setError('');setNotice('')
  try{const expected=Object.fromEntries(fields.map(k=>[k,item[k]]));await createBackendRecord(endpoint+'/'+encodeURIComponent(show(item.id))+'/details',{...form,expected});const q=new URLSearchParams({outlet,search});setData(await readBackendPayload(endpoint+'?'+q.toString()));const result=await readBackendPayload(endpoint+'/'+encodeURIComponent(show(item.id))+'/details');setDetail(result);setForm(old=>({...old,reason:''}));setNotice('Menu change saved with audit evidence. Refresh the selling menu before entering new orders.')}catch(e){setError(errorMessage(e))}finally{setBusy(false)}
 }
 const all=loaded?data.menu_items||[]:[]
 const categories=Array.from(new Set(all.map(row=>show(row.category)||'Uncategorized'))).sort()
 const rows=all.filter(row=>(!category||(show(row.category)||'Uncategorized')===category)&&(!status||(status==='hidden'?row.hidden===true:row.status===status)))
 const costing=detail.costing?.[0]
 return <section className="hs-workspace hs-pos-management">
  <header className="hs-panel hs-menu-heading"><h1>Points of Sale Management</h1><p>Menu items, categories, selling prices and recipe-cost targets · UGX</p></header>
  <section className="hs-panel"><div className="hs-panel-body hs-menu-controls">
   <label>Point of sale<select disabled={busy} value={outlet} onChange={e=>{setOutlet(e.target.value);setLoaded(false);setDetail({});setCategory('');setPage(0)}}><option value="">All property outlets</option>{(data.outlets||[]).map(o=><option key={show(o.id)} value={show(o.id)}>{show(o.name)}</option>)}</select></label>
   <label>Search menu<input disabled={busy} value={search} maxLength={180} onChange={e=>{setSearch(e.target.value);setLoaded(false);setDetail({})}} placeholder="Name, category or code"/></label>
   <label>Category<select disabled={busy} value={category} onChange={e=>{setCategory(e.target.value);setPage(0)}}><option value="">All categories</option>{categories.map(c=><option key={c}>{c}</option>)}</select></label>
   <label>Status<select disabled={busy} value={status} onChange={e=>{setStatus(e.target.value);setPage(0)}}>{['','draft','published','archived','hidden'].map(s=><option key={s} value={s}>{s||'All statuses'}</option>)}</select></label>
   <button className="hs-button hs-button-primary" disabled={busy} onClick={()=>void load()}>{busy?'Loading…':'Search / Refresh'}</button>
   <a className="hs-button" href="/recipes">New Menu Item / Recipe Costing</a>
  </div></section>
  {error&&<p role="alert" className="hs-menu-error">{error}</p>}{notice&&<p role="status">{notice}</p>}
  <section className="hs-panel"><div className="hs-panel-head"><h2>Menu register</h2><span>{rows.length} items</span></div><div className="hs-table-wrap"><table className="hs-table"><thead><tr>{['Menu item','Category','P.O.S','Price','Currency','Status','Visibility','Action'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{rows.slice(page*50,(page+1)*50).map(row=><tr key={show(row.id)}><td>{show(row.name)}<small> · {show(row.code)}</small></td><td>{show(row.category)||'Uncategorized'}</td><td>{show(row.outlet_name)}</td><td>{show(row.selling_price)}</td><td>UGX</td><td>{show(row.status)}</td><td>{row.hidden?'Hidden':'Visible'}</td><td><button className="hs-button" disabled={busy} onClick={()=>void getDetail(show(row.id))}>View / Edit</button></td></tr>)}</tbody></table></div>{!rows.length&&<p className="hs-empty">Load the menu register or choose different filters.</p>}<div className="hs-menu-controls hs-panel-body"><button className="hs-button" disabled={busy||page===0} onClick={()=>setPage(p=>p-1)}>Previous</button><button className="hs-button" disabled={busy||(page+1)*50>=rows.length} onClick={()=>setPage(p=>p+1)}>Next</button></div></section>
  {item&&<section className="hs-panel"><div className="hs-panel-head"><h2>{show(item.name)}</h2><span>{show(item.status)}</span></div><form className="hs-panel-body hs-menu-controls" onSubmit={e=>{e.preventDefault();void save()}}>
   <label>Menu category<input required={false} maxLength={80} disabled={busy||!canEdit} value={form.category} onChange={e=>setForm(o=>({...o,category:e.target.value}))}/></label>
   <label>Description<input maxLength={250} disabled={busy||!canEdit} value={form.description} onChange={e=>setForm(o=>({...o,description:e.target.value}))}/></label>
   <label>Price UGX<input required type="number" min="0" step=".01" disabled={busy||!canEdit} value={form.selling_price} onChange={e=>setForm(o=>({...o,selling_price:e.target.value}))}/></label>
   <label><input type="checkbox" disabled={busy||!canEdit} checked={form.hidden} onChange={e=>setForm(o=>({...o,hidden:e.target.checked}))}/> Hide from selling menu</label>
   <div className="hs-menu-cost"><strong>Auto Menu Pricing · preview</strong><p>Current WAC ingredient cost per serving: {show(costing?.cost)||'Unavailable'} UGX · Target cost {show(item.target_food_cost_percent)}%</p><p>Suggested price: {show(costing?.suggested_price)||'Unavailable'} UGX</p><p>{show(costing?.notice)}</p><button type="button" className="hs-button" disabled={busy||!canEdit||!costing?.suggested_price} onClick={()=>setForm(o=>({...o,selling_price:show(costing.suggested_price)}))}>Use suggestion for review</button></div>
   <label>Approved change reason<input required minLength={12} maxLength={250} disabled={busy||!canEdit} value={form.reason} onChange={e=>setForm(o=>({...o,reason:e.target.value}))}/></label>
   <button className="hs-button hs-button-primary" disabled={busy||!canEdit||item.status==='archived'||form.reason.trim().length<12}>Confirm & Save</button>
  </form><div className="hs-panel-body"><h3>Change history (latest 100)</h3>{(detail.history||[]).map(h=><p key={show(h.id)}>{show(h.created_at)} · {show(h.operator)} · {show(h.reason)} · {JSON.stringify(h.previous)} → {JSON.stringify(h.current)}</p>)}</div></section>}
  <p>Existing recipe costing remains the source for new menu items, ingredients and publishing. Hide does not delete a recipe or stop settlement of existing orders. Price suggestions do not change the tax policy or automatically publish prices.</p>
 </section>
}
