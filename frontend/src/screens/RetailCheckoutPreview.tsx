import {useProductBrand} from '../state/ProductBrandContext'
import {useRef,useState} from 'react'
import {Icon} from '../components/Icon'
import {sampleProducts,addDemoProduct,changeDemoQuantity,demoTotals,type Basket,type Product} from '../features/shared/retailPreview'
import './retail-preview.css'
const ugx=(v:number)=>v.toLocaleString('en-UG')
export default function RetailCheckoutPreview(){
 const brand=useProductBrand()
 const [basket,setBasket]=useState<Basket>({}),[query,setQuery]=useState(''),[notice,setNotice]=useState(''),[tender,setTender]=useState('')
 const scanner=useRef<HTMLInputElement>(null)
 const totals=demoTotals(basket), matches=sampleProducts.filter(p=>[p.barcode,p.sku,p.name].some(v=>v.toLowerCase().includes(query.trim().toLowerCase())))
 const add=(p:Product)=>{setBasket(b=>addDemoProduct(b,p.sku));setQuery('');setNotice(p.name+' added');scanner.current?.focus()}
 const reset=()=>{setBasket({});setQuery('');setTender('');setNotice('Demo basket cleared');scanner.current?.focus()}
 const cash=Number(tender)
 return <section className="retail-preview" aria-label="Retail checkout sandbox">
  <header><div><small>{brand.wordmark.toUpperCase()} / Retail</small><h1>Supermarket checkout</h1><p>Training prototype · fictional catalogue only</p></div><strong className="rp-label">SANDBOX — NO LIVE SALES</strong></header>
  <p className="rp-alert">This preview never creates receipts, stock movements, payment requests or accounting journals. Scan a sample code or click an item to try the checkout layout.</p>
  <div className="rp-grid">
   <section className="rp-panel"><form onSubmit={e=>{e.preventDefault();const match=sampleProducts.find(p=>p.barcode===query.trim()||p.sku===query.trim().toUpperCase());if(match)add(match);else if(matches.length===1&&query.trim())add(matches[0]);else setNotice('Select a matching sample item.')}}><label>Scan barcode or search product<input ref={scanner} value={query} onChange={e=>setQuery(e.target.value)} placeholder="Try 10000001" autoComplete="off" autoFocus/></label></form>
    <div className="rp-products">{matches.map(p=><button type="button" key={p.sku} onClick={()=>add(p)}><Icon name="inventory_2" size={20}/><strong>{p.name}</strong><small>{p.barcode}</small><b>UGX {ugx(p.price)}</b></button>)}</div>
    {!matches.length&&<p>No matching sample product.</p>}
    <p role="status">{notice}</p>
   </section>
   <section className="rp-panel"><div className="rp-heading"><h2>Current basket</h2><button type="button" onClick={reset}>Clear demo</button></div><div className="rp-table"><table><thead><tr><th>Product</th><th>Qty</th><th>Price</th><th>Total</th><th>Action</th></tr></thead><tbody>{sampleProducts.filter(p=>basket[p.sku]).map(p=><tr key={p.sku}><td>{p.name}</td><td><input type="number" aria-label={p.name+' quantity'} min="1" max="999" step="1" value={basket[p.sku]} onChange={e=>{if(e.target.value)setBasket(b=>changeDemoQuantity(b,p.sku,Number(e.target.value)))}}/></td><td>{ugx(p.price)}</td><td>{ugx(p.price*basket[p.sku])}</td><td><button type="button" aria-label={'Remove '+p.name} onClick={()=>setBasket(b=>changeDemoQuantity(b,p.sku,0))}><Icon name="delete" size={16}/></button></td></tr>)}</tbody></table></div>
    {!totals.items&&<p>Scan or select a sample product to start.</p>}
    <div className="rp-total"><span>{totals.items} units · Total payable</span><strong>UGX {ugx(totals.amount)}</strong></div>
    <label>Demo cash tendered (UGX)<input type="number" min="0" step="1" value={tender} onChange={e=>setTender(e.target.value)}/></label>
    <p>Illustrative change: {tender&&Number.isSafeInteger(cash)&&cash>=totals.amount?'UGX '+ugx(cash-totals.amount):'—'}</p>
    <button type="button" className="rp-primary" disabled={!totals.items||!tender||!Number.isSafeInteger(cash)||cash<totals.amount} onClick={()=>setNotice('Simulation only: cash calculation checked; no sale was saved.')}>Simulate cash checkout</button>
   </section>
  </div>
  <footer>Next: actual retail catalogue and prices, secure sale posting, till permissions, payments, receipt printing and offline reconciliation.</footer>
 </section>
}
