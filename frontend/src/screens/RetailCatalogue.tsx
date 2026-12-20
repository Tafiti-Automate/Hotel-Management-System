import {useCallback,useEffect,useRef,useState} from 'react'
import {readBackendPayload,createBackendRecord,captureSessionGuard,errorMessage} from '../lib/api'
import {useApp} from '../state/AppContext'
import './retail-preview.css'
import RetailImportPanel from './RetailImportPanel'
type Option={id:string;name:string}
type Unit=Option&{factor:string}
type Article=Option&{sku:string;barcode:string|null;units:Unit[]}
type Price={id:string;effective_date:string;retail_price:string;wholesale_price:string|null;wholesale_minimum:string|null;tax_category:string;tax_rate:string}
type Offer={id:string;name:string;sku:string;brand:string;unit:string;factor:string;weighted:boolean;barcodes:string[];stock_base:string;available_packs:string;active:boolean;conversion_ok:boolean;requires_fefo:boolean;fefo_enabled:boolean;price:Price|null;next_price?:Price|null;estimated_pack_cost?:string|null}
type Result={stores:Option[];results:Offer[];count:number;manager:boolean}
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
const emptyPrice=()=>({effective_date:today(),retail_price:'',wholesale_price:'',wholesale_minimum:'',tax_category:'standard',tax_rate:'',evidence:''})
export default function RetailCatalogue(){
 const app=useApp(),editor=app.user.role.toLowerCase().trim()==='cost controller'
 const [store,setStore]=useState(''),[q,setQ]=useState(''),[exact,setExact]=useState(false),[page,setPage]=useState(0)
 const [result,setResult]=useState<Result|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [articleSearch,setArticleSearch]=useState(''),[articles,setArticles]=useState<Article[]>([]),[article,setArticle]=useState(''),[unit,setUnit]=useState(''),[codes,setCodes]=useState(''),[weighted,setWeighted]=useState(false)
 const [price,setPrice]=useState(emptyPrice),[revision,setRevision]=useState(''),[promotion,setPromotion]=useState(false),[promotionEnd,setPromotionEnd]=useState(''),[saving,setSaving]=useState(false)
 const seq=useRef(0),articleSeq=useRef(0),lock=useRef(false)
 const load=useCallback(async()=>{
  const id=++seq.current,current=captureSessionGuard();setLoading(true);setError('')
  try{const p=new URLSearchParams({store,offset:String(page*50),[exact?'barcode':'q']:q})
   const data=await readBackendPayload<Result>('retail-catalogue/?'+p.toString())
   if(current()&&id===seq.current){setResult(data);if(!store&&data.stores.length===1)setStore(data.stores[0].id)}
  }catch(e){if(current()&&id===seq.current){setResult(null);setError(errorMessage(e))}}finally{if(current()&&id===seq.current)setLoading(false)}
 },[store,q,exact,page])
 useEffect(()=>{const timer=setTimeout(()=>void load(),q&&!exact?250:0);return()=>{clearTimeout(timer);seq.current++}},[load,q,exact])
 useEffect(()=>{const id=++articleSeq.current,current=captureSessionGuard();setArticles([]);if(!editor||articleSearch.trim().length<2)return
  const timer=setTimeout(()=>{void readBackendPayload<{results:Article[]}>('retail-catalogue/articles/?q='+encodeURIComponent(articleSearch)).then(r=>{if(current()&&id===articleSeq.current)setArticles(r.results)}).catch(e=>{if(current()&&id===articleSeq.current)setError(errorMessage(e))})},250)
  return()=>{clearTimeout(timer);articleSeq.current++}
 },[articleSearch,editor])
 const save=async()=>{
  if(!editor||!store||lock.current)return
  lock.current=true;setSaving(true);setError('');setNotice('')
  const current=captureSessionGuard()
  const payload=promotion&&revision?{effective_date:price.effective_date,promotion_end:promotionEnd,retail_price:price.retail_price,evidence:price.evidence}:{...price,wholesale_price:price.wholesale_price||null,wholesale_minimum:price.wholesale_minimum||null}
  try{if(revision)await createBackendRecord('retail-catalogue/'+revision+'/prices',payload)
   else await createBackendRecord('retail-catalogue',{store,item:article,unit,weighted,barcodes:codes.split(/[\n,]+/).map(v=>v.trim()).filter(Boolean),price:payload})
   if(current()){setNotice(promotion?'Promotion and automatic regular-price restoration scheduled.':revision?'Price revision recorded.':'Retail offer created.');setRevision('');setPromotion(false);setPromotionEnd('');setPrice(emptyPrice());setArticle('');setUnit('');setCodes('');setWeighted(false);await load()}
  }catch(e){if(current())setError(errorMessage(e))}finally{lock.current=false;if(current())setSaving(false)}
 }
 const selected=articles.find(a=>a.id===article)
 const fmt=(v:string|null|undefined)=>v==null?'—':Number(v).toLocaleString('en-UG',{maximumFractionDigits:4})
 return <section className="retail-preview"><header><div><small>TAFITI AXIS / Retail</small><h1>Product catalogue</h1><p>Outlet-specific selling units, barcode aliases and price revisions</p></div><strong className="rp-label">CATALOGUE ONLY · NO SALES</strong></header>
 {error&&<p role="alert" className="rp-alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
 <section className="rp-panel"><div className="rp-heading"><label>Outlet<select value={store} disabled={saving} onChange={e=>{setStore(e.target.value);setPage(0);setRevision('');setPromotion(false);setPromotionEnd('');setPrice(emptyPrice());setArticle('');setUnit('');setResult(null)}}><option value="">Choose assigned outlet</option>{(result?.stores||[]).map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label><label>Search<input value={q} onChange={e=>{setQ(e.target.value);setPage(0)}} placeholder="Name, SKU or barcode"/></label><label><input type="checkbox" checked={exact} onChange={e=>{setExact(e.target.checked);setPage(0)}}/> Exact barcode</label><button disabled={loading||saving} onClick={()=>void load()}>Refresh</button></div>
 <p>{loading?'Loading…':(result?.count??0)+' configured offers'} · Availability is advisory; stock is not reserved.</p>
 <div className="rp-table"><table><thead><tr>{['Product','Unit / factor','Barcodes','Retail UGX','Wholesale UGX','Tax category / rate','Available packs','Status',...(result?.manager?['Estimated cost UGX']:[]),...(editor?['Action']:[])].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{!loading&&(result?.results||[]).map(o=><tr key={o.id}><td>{o.name}<small> · {o.sku}</small></td><td>{o.unit} × {fmt(o.factor)}{o.weighted?' · weighed':''}</td><td>{o.barcodes.join(', ')}</td><td>{fmt(o.price?.retail_price)}{o.next_price&&<small> · Next: {fmt(o.next_price.retail_price)} on {o.next_price.effective_date}</small>}</td><td>{fmt(o.price?.wholesale_price)}{o.price?.wholesale_minimum?' / min '+fmt(o.price.wholesale_minimum):''}</td><td>{o.price?o.price.tax_category+' / '+fmt(o.price.tax_rate)+'%':'No effective price'}</td><td>{fmt(o.available_packs)}</td><td>{!o.active?'Inactive':!o.conversion_ok?'Conversion review':o.requires_fefo?(o.fefo_enabled?'FEFO controlled':'FEFO disabled'):!o.price?'Price pending':'Configured'}</td>{result?.manager&&<td>{fmt(o.estimated_pack_cost)}</td>}{editor&&<td><button disabled={saving} onClick={()=>{setRevision(o.id);setPromotion(false);setPromotionEnd('');setPrice({...emptyPrice(),retail_price:o.price?.retail_price||'',wholesale_price:o.price?.wholesale_price||'',wholesale_minimum:o.price?.wholesale_minimum||'',tax_category:o.price?.tax_category||'standard',tax_rate:o.price?.tax_rate||''})}}>Revise price</button>{o.price&&!o.next_price&&<button disabled={saving||!o.active} onClick={()=>{setRevision(o.id);setPromotion(true);setPromotionEnd('');setPrice({...emptyPrice(),tax_category:o.price?.tax_category||'standard',tax_rate:o.price?.tax_rate||''})}}>Schedule promotion</button>}</td>}</tr>)}</tbody></table></div>
 <div className="rp-heading"><button disabled={loading||page===0} onClick={()=>setPage(p=>p-1)}>Previous</button><span>Page {page+1}</span><button disabled={loading||((page+1)*50>=(result?.count??0))} onClick={()=>setPage(p=>p+1)}>Next</button></div></section>
 {editor&&store&&<form className="rp-panel" onSubmit={e=>{e.preventDefault();void save()}}><div className="rp-heading"><h2>{promotion?'Schedule temporary promotion':revision?'Schedule price revision':'Configure selling unit'}</h2>{revision&&<button type="button" onClick={()=>{setRevision('');setPromotion(false);setPromotionEnd('');setPrice(emptyPrice())}}>Cancel revision</button>}</div>
 {!revision&&<><label>Find existing resale article<input disabled={saving} value={articleSearch} onChange={e=>{setArticleSearch(e.target.value);setArticle('');setUnit('')}} placeholder="Search at least two characters"/></label><label>Article<select required disabled={saving} value={article} onChange={e=>{setArticle(e.target.value);setUnit('');setCodes(articles.find(a=>a.id===e.target.value)?.barcode||'')}}><option value="">Select article</option>{articles.map(a=><option key={a.id} value={a.id}>{a.name} · {a.sku}</option>)}</select></label><label>Selling unit<select required value={unit} disabled={saving} onChange={e=>setUnit(e.target.value)}><option value="">Choose configured unit</option>{selected?.units.map(u=><option key={u.id} value={u.id}>{u.name} × {u.factor}</option>)}</select></label><label>Barcode aliases (comma or newline separated)<textarea required value={codes} onChange={e=>setCodes(e.target.value)} disabled={saving}/></label><label><input type="checkbox" checked={weighted} onChange={e=>setWeighted(e.target.checked)}/> Sold by weight (configuration only)</label></>}
 <label>Effective date<input required type="date" min={today()} value={price.effective_date} onChange={e=>setPrice({...price,effective_date:e.target.value})}/></label>
 {promotion&&<><label>Restore regular price on<input type="date" required min={price.effective_date} value={promotionEnd} onChange={e=>setPromotionEnd(e.target.value)}/></label><p>The promotional price applies from the start date until the day before restoration. The current approved tax treatment is preserved; an existing future price schedule cannot be overwritten.</p></>}
 <label>{promotion?'Promotional price, tax inclusive (UGX)':'Retail price, tax inclusive (UGX)'}<input required type="number" min=".01" step=".01" value={price.retail_price} onChange={e=>setPrice({...price,retail_price:e.target.value})}/></label>
 {!promotion&&<><label>Wholesale price (optional)<input type="number" min=".01" step=".01" value={price.wholesale_price} onChange={e=>setPrice({...price,wholesale_price:e.target.value})}/></label><label>Wholesale minimum selling units<input type="number" min=".0001" step=".0001" value={price.wholesale_minimum} onChange={e=>setPrice({...price,wholesale_minimum:e.target.value})}/></label>
 <label>Tax category<select value={price.tax_category} onChange={e=>setPrice({...price,tax_category:e.target.value,tax_rate:e.target.value==='standard'?'':'0'})}><option value="standard">Standard</option><option value="zero">Zero-rated</option><option value="exempt">Exempt</option></select></label><label>Approved tax rate (%)<input required type="number" min="0" max="100" step=".0001" value={price.tax_rate} onChange={e=>setPrice({...price,tax_rate:e.target.value})}/></label></>}
 <label>Price and tax policy evidence<input required minLength={12} maxLength={500} value={price.evidence} onChange={e=>setPrice({...price,evidence:e.target.value})}/></label><button className="rp-primary" disabled={saving}>{saving?'Saving…':promotion?'Schedule promotion':revision?'Record price revision':'Create retail offer'}</button></form>}
 {editor&&store&&<RetailImportPanel key={store} store={store} onComplete={()=>void load()}/>}
 <footer>Configure stock articles and conversions in the existing article master first. Prices are manually configured and audited, not a tax compliance certification. Live selling requires the separately enabled pilots. Weighted barcode parsing is not enabled.</footer></section>
}
