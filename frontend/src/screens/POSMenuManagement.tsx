import {confirmAction} from '../lib/systemDialogs'
import { useCallback, useEffect, useRef, useState } from 'react'
import { readBackendPayload, createBackendRecord, errorMessage, captureSessionGuard } from '../lib/api'
import type { Row } from '../lib/data'
import { useApp } from '../state/AppContext'
import { Icon } from '../components/Icon'
import { RowAction } from '../components/RowAction'
import MenuItemPhoto from '../components/MenuItemPhoto'
import { useDrawerFocus } from '../lib/useDrawerFocus'
import { prepareProductPhoto } from '../features/shared/retailProductImages'
import { menuText as show, menuPrice as price, menuCategory, menuSubcategory, menuGroups, filterMenu, menuSummary, menuFields, menuChanges } from '../features/shared/menuCatalogue'

const endpoint='hospitality-menu-management'
const emptyForm={category:'',subcategory:'',description:'',hidden:false,selling_price:'',reason:''}
const editableFields=['category','subcategory','description','hidden','selling_price'] as const
type Form=typeof emptyForm
type Catalogue={menu_items:Row[];outlets:Row[]}
type Details={item:Row[];costing:Row[];history:Row[]}
const statusLabel=(row:Row)=>row.hidden===true?'Hidden':row.status==='published'&&Number(row.selling_price)>0?'Available':row.status==='published'?'Unpriced':show(row.status)
const titleCase=(text:string)=>text.charAt(0).toUpperCase()+text.slice(1)
const fieldLabel:Record<string,string>={category:'Category',description:'Description',hidden:'Visibility',selling_price:'Selling price',subcategory:'Subcategory',photo_revision:'Photograph'}
const fieldValue=(key:string,value:unknown)=>key==='photo_revision'?(value?'Registered photo':'No photo'):key==='hidden'?(value===true?'Hidden':'Visible'):key==='selling_price'?'UGX '+price(value):show(value)||'—'
const formFor=(row:Row):Form=>({category:show(row.category),subcategory:show(row.subcategory),description:show(row.description),hidden:row.hidden===true,selling_price:show(row.selling_price),reason:''})
const detailPath=(id:string)=>endpoint+'/'+encodeURIComponent(id)+'/details'
const pageSize=15

export default function POSMenuManagement(){
 const app=useApp()
 const canEdit=app.user.permissions.includes('materials_control.change_recipe')
 const [outlet,setOutlet]=useState(''),[search,setSearch]=useState(''),[query,setQuery]=useState('')
 const [category,setCategory]=useState(''),[status,setStatus]=useState(''),[subcategory,setSubcategory]=useState('')
 const [section,setSection]=useState<'items'|'categories'|'subcategories'|'availability'>('items'),[view,setView]=useState<'grid'|'list'>('grid')
 const [photoFile,setPhotoFile]=useState<File|null>(null),[removePhoto,setRemovePhoto]=useState(false),[detailTab,setDetailTab]=useState<'details'|'pricing'|'history'>('details')
 const [data,setData]=useState<Catalogue|null>(null),[detail,setDetail]=useState<Details|null>(null)
 const [selected,setSelected]=useState(''),[form,setForm]=useState<Form>(emptyForm)
 const [loading,setLoading]=useState(true),[detailLoading,setDetailLoading]=useState(false),[saving,setSaving]=useState(false)
 const [error,setError]=useState(''),[detailError,setDetailError]=useState(''),[notice,setNotice]=useState('')
 const [page,setPage]=useState(0)
 const listSeq=useRef(0),detailSeq=useRef(0),saveLock=useRef(false)
 const editorRef=useRef<HTMLElement>(null)
 const item=detail?.item?.[0],costing=detail?.costing?.[0]
 const editable=canEdit&&item?.status!=='archived'&&!saving&&!detailLoading
 const all=data?.menu_items??[],summary=menuSummary(all)
 const categories=Array.from(new Set(all.map(menuCategory))).sort()
 const subcategories=Array.from(new Set(filterMenu(all,category,'').map(menuSubcategory))).sort()
 const rows=filterMenu(all,category,status,subcategory)

 const maxPage=Math.max(0,Math.ceil(rows.length/pageSize)-1),safePage=Math.min(page,maxPage)
 const visibleRows=rows.slice(safePage*pageSize,(safePage+1)*pageSize)
 const groups=menuGroups(rows,section==='subcategories'?'subcategory':'category')
 const changed=!!item&&(Boolean(photoFile)||removePhoto||editableFields.some(key=>key==='selling_price'?Number(form[key])!==Number(item[key]):key==='hidden'?form[key]!==item[key]:form[key]!==show(item[key])))
 useEffect(()=>{const timer=window.setTimeout(()=>setQuery(search.trim()),300);return()=>window.clearTimeout(timer)},[search])
 const load=useCallback(async()=>{
  const seq=++listSeq.current,current=captureSessionGuard()
  setLoading(true);setError('')
  try{
   const q=new URLSearchParams({outlet,search:query})
   const result=await readBackendPayload<Catalogue>(endpoint+'?'+q.toString())
   if(!Array.isArray(result?.menu_items)||!Array.isArray(result?.outlets))throw Error('Menu catalogue response is unavailable.')
   if(current()&&seq===listSeq.current){setData(result);setPage(0);setCategory(old=>old&&result.menu_items.some(r=>menuCategory(r)===old)?old:'');setSubcategory(old=>old&&result.menu_items.some(r=>menuSubcategory(r)===old)?old:'')}
  }catch(e){if(current()&&seq===listSeq.current){setData(null);setError(errorMessage(e))}}
  finally{if(current()&&seq===listSeq.current)setLoading(false)}
 },[outlet,query])
 useEffect(()=>{void load();return()=>{listSeq.current++}},[load])
 useEffect(()=>()=>{detailSeq.current++},[])
 const closeEditor=()=>{detailSeq.current++;setPhotoFile(null);setRemovePhoto(false);setSelected('');setDetail(null);setDetailLoading(false);setDetailError('');setNotice('')}
 const requestClose=async ()=>{if(!saving&&(!changed||(await confirmAction('Discard unsaved menu changes?'))))closeEditor()}
 useDrawerFocus(editorRef,Boolean(selected),requestClose,saving)
 const getDetail=async(id:string)=>{
  if(saving||saveLock.current)return
  if(changed&&!(await confirmAction('Discard unsaved menu changes?')))return
  const seq=++detailSeq.current,current=captureSessionGuard()
  setSelected(id);setDetail(null);setDetailLoading(true);setDetailTab('details');setPhotoFile(null);setRemovePhoto(false);setDetailError('');setNotice('')
  try{
   const result=await readBackendPayload<Details>(detailPath(id))
   if(!result?.item?.[0])throw Error('Menu item details are unavailable.')
   if(current()&&seq===detailSeq.current){setDetail(result);setForm(formFor(result.item[0]))}
  }catch(e){if(current()&&seq===detailSeq.current)setDetailError(errorMessage(e))}
  finally{if(current()&&seq===detailSeq.current)setDetailLoading(false)}
 }
 const save=async()=>{
  if(!item||!editable||!changed||form.reason.trim().length<12||saveLock.current)return
  if(!form.selling_price.trim()||!Number.isFinite(Number(form.selling_price))||Number(form.selling_price)<0){setDetailError('Enter a valid non-negative selling price.');setDetailTab('pricing');return}
  if(!(await confirmAction('Save these menu changes? Existing order prices will remain unchanged.')))return
  saveLock.current=true;setSaving(true);setDetailError('');setNotice('')
  const current=captureSessionGuard(),seq=detailSeq.current,id=show(item.id)
  try{
   const expected=Object.fromEntries(menuFields.map(k=>[k,item[k]]))
   const image=photoFile?await prepareProductPhoto(photoFile):removePhoto?null:undefined
   if(!current()||seq!==detailSeq.current)return
   const result=await createBackendRecord(detailPath(id),{...form,expected,...(image!==undefined?{image}:{})})
   if(!current()||seq!==detailSeq.current)return
   const updated=(result as {item?:Row[]}).item?.[0]
   if(updated){setDetail(old=>old?{...old,item:[updated]}:old);setForm(formFor(updated));setData(old=>old?{...old,menu_items:old.menu_items.map(row=>show(row.id)===id?updated:row)}:old)}
   else{setDetail(null)}
   setPhotoFile(null);setRemovePhoto(false);setNotice('Menu changes saved. Existing order prices are unchanged.')
   try{
    const fresh=await readBackendPayload<Details>(detailPath(id))
    if(!fresh?.item?.[0])throw Error('Missing refreshed item')
    if(current()&&seq===detailSeq.current){setDetail(fresh);setForm(formFor(fresh.item[0]))}
   }catch{if(current()&&seq===detailSeq.current){setDetail(null);setDetailError('Changes were saved, but the refreshed details are unavailable. Reopen the item before making another change.')}}
   if(current())void load()
  }catch(e){if(current()&&seq===detailSeq.current)setDetailError(errorMessage(e))}
  finally{saveLock.current=false;if(current()&&seq===detailSeq.current)setSaving(false)}
 }
 const reset=()=>{setOutlet('');setSearch('');setQuery('');setCategory('');setSubcategory('');setStatus('');setPage(0)}
 const changeForm=<K extends keyof Form>(key:K,value:Form[K])=>setForm(old=>({...old,[key]:value}))
 return <section className="axis-menu-management" aria-label="Points of Sale Management">
  <header className="amm-heading"><div className="amm-heading-main"><span className="amm-heading-icon"><Icon name="restaurant_menu" size={25}/></span><div><p className="amm-eyebrow">Food & beverage / Catalogue</p><h1>Points of Sale Management</h1><p className="amm-subtitle">Manage menu items, selling prices and outlet availability.</p></div></div><a className="amm-button amm-primary" href="/recipes"><Icon name="add" size={17}/>New menu item / recipe</a></header>
  <div className="amm-metrics" aria-label="Catalogue summary">{[
   ['restaurant_menu','Menu items',summary.total,''],
   ['check_circle','Available to sell',summary.available,'available'],
   ['edit_note','Draft recipes',summary.draft,'draft'],
   ['visibility_off','Hidden items',summary.hidden,'hidden'],
  ].map(([icon,label,value,key])=><button type="button" key={String(label)} className="amm-metric" aria-pressed={status===key} onClick={()=>{setStatus(String(key));setPage(0)}} disabled={loading||!data}><span className="amm-metric-icon"><Icon name={String(icon)} size={19}/></span><span><small>{label}</small><strong>{data&&!loading?value:'—'}</strong></span></button>)}</div>
  <nav className="axis-fb-tabs" aria-label="Menu sections">{([['items','Menu items','restaurant_menu'],['categories','Categories','category'],['subcategories','Subcategories','layers'],['availability','Availability','check_circle']] as const).map(([key,label,icon])=><button key={key} type="button" aria-pressed={section===key} onClick={()=>{setSection(key);setPage(0);setCategory('');setSubcategory('');setStatus('')}}><Icon name={icon} size={17}/>{label}</button>)}</nav>
  <section className="amm-panel amm-catalogue">
   <div className="amm-panel-head"><div><h2>{section==='categories'?'Menu categories':section==='subcategories'?'Menu subcategories':section==='availability'?'Menu availability':'Menu catalogue'}</h2><p>All prices in UGX · {data&&!loading?rows.length+' matching items':'Catalogue data'}</p></div><div className="axis-fb-view-actions">{section==='items'&&<div className="axis-fb-segment" aria-label="Catalogue display"><button type="button" aria-pressed={view==='grid'} onClick={()=>setView('grid')}><Icon name="grid_view" size={16}/>Grid</button><button type="button" aria-pressed={view==='list'} onClick={()=>setView('list')}><Icon name="view_list" size={16}/>List</button></div>}<button type="button" className="amm-button" disabled={loading||saving} onClick={()=>void load()}><Icon name="refresh" size={16}/>Refresh</button></div></div>
   <div className="amm-filters">
    <label className="amm-search"><span>Search menu</span><span className="amm-search-input"><Icon name="search" size={17}/><input value={search} maxLength={180} onChange={e=>setSearch(e.target.value)} placeholder="Item name, code or category"/></span></label>
    <label>Outlet<select value={outlet} onChange={e=>{setOutlet(e.target.value);setCategory('');setSubcategory('');setPage(0)}}><option value="">All property outlets</option>{(data?.outlets??[]).map(o=><option key={show(o.id)} value={show(o.id)}>{show(o.name)}</option>)}</select></label>
    <label>Category<select value={category} onChange={e=>{setCategory(e.target.value);setSubcategory('');setPage(0)}}><option value="">All categories</option>{categories.map(c=><option key={c}>{c}</option>)}</select></label>
    <label>Subcategory<select value={subcategory} onChange={e=>{setSubcategory(e.target.value);setPage(0)}}><option value="">All subcategories</option>{subcategories.map(c=><option key={c}>{c}</option>)}</select></label>
    <label>Status<select value={status} onChange={e=>{setStatus(e.target.value);setPage(0)}}>{[['','All statuses'],['available','Available'],['draft','Draft'],['published','Published'],['archived','Archived'],['hidden','Hidden']].map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
    <button type="button" className="amm-button amm-quiet" onClick={reset}><Icon name="filter_alt_off" size={16}/>Clear</button>
   </div>
   {error&&<div className="amm-feedback amm-error" role="alert">{error} <button type="button" onClick={()=>void load()} className="amm-button">Try again</button></div>}
   {(section==='categories'||section==='subcategories')?<div className="axis-fb-groups">{!loading&&groups.map(g=><button key={JSON.stringify([g.category,g.subcategory])} className="axis-fb-group" type="button" onClick={()=>{setCategory(g.category);setSubcategory(g.subcategory);setSection('items');setPage(0)}}><MenuItemPhoto item={g.items[0]} variant="thumb"/><span><small>{section==='subcategories'?g.category:'Category'}</small><strong>{g.subcategory||g.category}</strong><small>{g.items.length} items</small></span><Icon name="chevron_right" size={18}/></button>)}</div>:section==='items'&&view==='grid'?<div className="axis-fb-catalogue-layout"><aside className="axis-fb-category-filter"><h3>Categories</h3>{['',...categories].map(c=><button type="button" key={c} aria-pressed={category===c} onClick={()=>{setCategory(c);setSubcategory('');setPage(0)}}><span>{c||'All items'}</span><b>{filterMenu(all,c,status).length}</b></button>)}</aside><div className="axis-fb-menu-grid" aria-busy={loading}>{!loading&&visibleRows.map(row=><button type="button" key={show(row.id)} className="axis-fb-menu-card" disabled={saving} aria-label={`View ${show(row.name)}`} onClick={()=>void getDetail(show(row.id))}><MenuItemPhoto item={row}/><div><small>{menuCategory(row)}{show(row.subcategory)?' · '+show(row.subcategory):''}</small><strong>{show(row.name)}</strong><span className="axis-fb-price-row"><b>UGX {price(row.selling_price)}</b><span className="amm-status" data-status={statusLabel(row).toLowerCase()}>{titleCase(statusLabel(row))}</span></span></div></button>)}</div></div>:   <div className="amm-table-wrap" aria-busy={loading}><table className="amm-table"><thead><tr>{['Menu item','Outlet','Category','Selling price','Status',''].map((label,i)=><th key={i} scope="col">{label||'Action'}</th>)}</tr></thead><tbody>{!loading&&visibleRows.map(row=><tr key={show(row.id)} className={selected===show(row.id)?'is-selected':''}><td><div className="amm-item"><MenuItemPhoto item={row} variant="thumb"/><div><strong>{show(row.name)}</strong><small>{show(row.code)||'No code'}</small></div></div></td><td>{show(row.outlet_name)}</td><td>{menuCategory(row)}{show(row.subcategory)&&<small className="axis-fb-subcategory">{show(row.subcategory)}</small>}</td><td className="amm-price">{price(row.selling_price)}</td><td><span className="amm-status" data-status={statusLabel(row).toLowerCase()}>{titleCase(statusLabel(row))}</span></td><td><RowAction icon={canEdit?'edit':'visibility'} label={`${canEdit?'Edit':'View'} menu item ${show(row.name)}`} disabled={saving} onClick={()=>void getDetail(show(row.id))}/></td></tr>)}</tbody></table></div>}
   {loading?<div className="amm-empty" role="status"><span className="amm-spinner"/><strong>Loading menu catalogue…</strong></div>:!error&&!rows.length?<div className="amm-empty"><Icon name="restaurant_menu" size={30}/><strong>{all.length?'No matching menu items':'No menu items found'}</strong><p>{all.length?'Try clearing the filters.':'Choose another outlet, search again or create a recipe.'}</p><button type="button" className="amm-button" onClick={reset}>Clear filters</button></div>:null}
   {(section==='items'||section==='availability')&&<footer className="amm-pagination"><span>{!loading&&rows.length?show(safePage*pageSize+1)+'–'+show(Math.min((safePage+1)*pageSize,rows.length))+' of '+rows.length:'0 items'}</span><div><button type="button" className="amm-button" aria-label="Previous page" disabled={loading||safePage===0} onClick={()=>setPage(safePage-1)}><Icon name="chevron_left" size={16}/>Previous</button><span>{safePage+1} / {maxPage+1}</span><button type="button" className="amm-button" aria-label="Next page" disabled={loading||safePage>=maxPage} onClick={()=>setPage(safePage+1)}>Next<Icon name="chevron_right" size={16}/></button></div></footer>}
  </section>
  {selected&&<><div className="axis-fb-editor-backdrop" onMouseDown={requestClose}/><section ref={editorRef} className="amm-panel amm-editor axis-fb-editor-drawer" role="dialog" aria-modal="true" aria-label="Menu item editor" tabIndex={-1}><header className="amm-panel-head"><div><h2>{item?show(item.name):'Menu item details'}</h2><p>{item?show(item.outlet_name)+' · '+show(item.code):'Review item and pricing'}</p></div><button type="button" className="amm-button" disabled={saving} data-drawer-initial-focus onClick={requestClose}><Icon name="close" size={17}/>Close</button></header>
   {detailError&&<p className="amm-feedback amm-error" role="alert">{detailError}</p>}{notice&&<p className="amm-feedback amm-success" role="status">{notice}</p>}
   {detailLoading&&<div className="amm-empty" role="status">Loading item details…</div>}
   {!detailLoading&&!item&&<div className="amm-empty"><button type="button" className="amm-button" onClick={()=>void getDetail(selected)}>Reload item</button></div>}
   {item&&<><div className="axis-fb-editor-photo"><MenuItemPhoto item={item} variant="detail"/><div><h3>{show(item.name)}</h3><p>UGX {price(item.selling_price)} · {statusLabel(item)}</p><p>{show(item.outlet_name)}</p></div></div><nav className="axis-fb-tabs axis-fb-editor-tabs" aria-label="Item detail sections">{([['details','Details & visibility'],['pricing','Recipe & pricing'],['history','Change history']] as const).map(([key,label])=><button type="button" key={key} aria-pressed={detailTab===key} onClick={()=>setDetailTab(key)}>{label}</button>)}</nav><form noValidate onSubmit={e=>{e.preventDefault();void save()}}><div className="amm-editor-grid"><div className="amm-fields" hidden={detailTab!=='details'}><h3>Menu details</h3><label>Category<input maxLength={80} disabled={!editable} value={form.category} onChange={e=>changeForm('category',e.target.value)}/></label><label>Subcategory<input maxLength={80} disabled={!editable} value={form.subcategory} onChange={e=>changeForm('subcategory',e.target.value)}/></label><label>Description<textarea maxLength={250} disabled={!editable} value={form.description} onChange={e=>changeForm('description',e.target.value)} placeholder="Optional menu description"/></label><label className="amm-toggle"><input type="checkbox" disabled={!editable} checked={form.hidden} onChange={e=>changeForm('hidden',e.target.checked)}/><span>Hide from selling menu<small>Existing orders remain valid.</small></span></label><label>Menu photograph<input type="file" accept="image/jpeg,image/png,image/webp" disabled={!editable} onChange={e=>{setPhotoFile(e.target.files?.[0]||null);setRemovePhoto(false);e.target.value=''}}/></label>{photoFile&&<small>Selected: {photoFile.name}</small>}{show(item.photo_revision)&&<button type="button" className="amm-button" disabled={!editable} onClick={()=>{setPhotoFile(null);setRemovePhoto(!removePhoto)}}>{removePhoto?'Keep registered photo':'Remove registered photo'}</button>}<small>Use a photograph of the actual dish served by this outlet.</small></div>
    <aside className="amm-cost" hidden={detailTab!=='pricing'}><h3>Pricing guidance</h3><label>Selling price (UGX)<input required type="number" min="0" step=".01" disabled={!editable} value={form.selling_price} onChange={e=>changeForm('selling_price',e.target.value)}/></label><dl><div><dt>Ingredient cost / serving</dt><dd>{costing?.cost!=null?'UGX '+price(costing.cost):'Unavailable'}</dd></div><div><dt>Target food cost</dt><dd>{show(item.target_food_cost_percent)}%</dd></div><div><dt>Suggested selling price</dt><dd className="amm-suggested">{costing?.suggested_price!=null?'UGX '+price(costing.suggested_price):'Unavailable'}</dd></div></dl><p>{show(costing?.notice)}</p><button type="button" className="amm-button" disabled={!editable||costing?.suggested_price==null} onClick={()=>changeForm('selling_price',show(costing?.suggested_price))}>Use suggested price</button></aside>
    </div><div className="amm-save"><label>Approved change reason<textarea required minLength={12} maxLength={250} disabled={!editable} value={form.reason} onChange={e=>changeForm('reason',e.target.value)} placeholder="Explain why this change is required (at least 12 characters)"/></label><div><button className="amm-button amm-primary" disabled={!editable||!changed||form.reason.trim().length<12}>{saving?'Saving…':'Save changes'}</button>{!editable&&!saving&&<small>{item.status==='archived'?'Archived recipe · read only':'Read-only access'}</small>}</div></div></form>
    <details open={detailTab==='history'} className="amm-history" hidden={detailTab!=='history'}><summary>Change history <span>{detail?.history?.length??0} records</span></summary>{!detail?.history?.length&&<p>No recorded menu changes.</p>}{detail?.history?.map(h=><article key={show(h.id)}><header><strong>{show(h.operator)}</strong><small>{new Date(show(h.created_at)).toLocaleString('en-UG',{timeZone:'Africa/Kampala'})}</small></header><p>{show(h.reason)}</p><dl>{menuChanges(h.previous,h.current).map(c=><div key={c.key}><dt>{fieldLabel[c.key]}</dt><dd><span>{fieldValue(c.key,c.before)}</span><Icon name="arrow_forward" size={14}/><strong>{fieldValue(c.key,c.after)}</strong></dd></div>)}</dl></article>)}</details></>}
  </section></>}
  <footer className="amm-footnote"><Icon name="info" size={16}/>Recipe costing remains the source for ingredients and publishing. Suggested prices require review and do not change tax policy.</footer>
 </section>
}
