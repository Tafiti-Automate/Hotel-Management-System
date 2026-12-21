'use client'
import {useProductBrand} from '../state/ProductBrandContext'
import {useReducer,useState,useRef,useEffect} from 'react'
import {ArrowLeft,Barcode,ShoppingCart,Package,ReceiptText,Wallet,Plus,Minus,Trash2,RotateCcw,Search,ShieldCheck,Store} from 'lucide-react'
import {products,initial,reduce,total,sales,expected,amount,type Product} from '../features/shared/publicRetailDemo'
import './public-retail-demo.css'
const money=(n:number)=>'UGX '+n.toLocaleString('en-UG')
const groups=['All',...new Set(products.map(p=>p.category))]
export default function PublicRetailDemo(){
 const brand=useProductBrand()
 const [state,dispatch]=useReducer(reduce,undefined,initial)
 const [query,setQuery]=useState(''),[category,setCategory]=useState('All'),[float,setFloat]=useState('50000'),[tender,setTender]=useState(''),[counted,setCounted]=useState('')
 const [showReset,setShowReset]=useState(false),[showReceipts,setShowReceipts]=useState(false)
 const search=useRef<HTMLInputElement>(null)
 const due=total(state.basket),cash=amount(tender),last=state.receipts.at(-1)
 const matches=products.filter(p=>(category==='All'||p.category===category)&&[p.name,p.sku,p.barcode].some(v=>v.toLowerCase().includes(query.trim().toLowerCase())))
 const add=(p:Product)=>{dispatch({type:'add',sku:p.sku});setQuery('');search.current?.focus()}
 const ready=state.open&&state.basket.length>0&&cash!==null&&cash>=due
 const pay=()=>{if(ready){dispatch({type:'pay',amount:tender});setTender('');search.current?.focus()}}
 useEffect(()=>{
  const listener=(event:KeyboardEvent)=>{if(event.key==='F2'){event.preventDefault();search.current?.focus()}if(event.key==='F12'&&ready){event.preventDefault();dispatch({type:'pay',amount:tender});setTender('');search.current?.focus()}}
  window.addEventListener('keydown',listener);return()=>window.removeEventListener('keydown',listener)
 },[ready,tender])
 return <main className="axis-public-retail">
  <header className="adr-top"><div className="adr-brand"><Store size={25}/><div><b>{brand.id==='i3'?brand.wordmark:<>TAFITI <span>AXIS</span></>}</b><small>Retail point of sale</small></div></div><div className="adr-top-end"><span className="adr-tag"><ShieldCheck size={16}/> TRAINING ONLY</span><a href="/login"><ArrowLeft size={17}/> Staff login</a></div></header>
  <div className="adr-content">
   <div className="adr-heading"><div><small>SUPERMARKET / COUNTER 01</small><h1>Cashier workspace</h1><p>Explore checkout using sample products and fictional cash.</p></div><div className="adr-cashier"><span className="adr-avatar">DC</span><div><b>Demo cashier</b><small>Guest training access</small></div></div></div>
   <div className="adr-warning"><ShieldCheck size={19}/><span><b>Fictional demonstration.</b> No real payments, customer information, hotel records or accounting transactions. Refreshing clears this session.</span></div>
   <div className="adr-metrics"><article><small>Till status</small><b>{state.open?'Open':state.closing!==null?'Closed':'Not open'}</b></article><article><small>Simulated sales</small><b>{money(sales(state))}</b></article><article><small>Completed baskets</small><b>{state.receipts.length}</b></article><article><small>Expected cash</small><b>{money(expected(state))}</b></article></div>
   {!state.open&&state.closing===null&&<form className="adr-till" onSubmit={e=>{e.preventDefault();dispatch({type:'open',amount:float})}}><div><h2>Start training shift</h2><p>Choose a fictional opening cash float.</p></div><label>Opening float (UGX)<input inputMode="numeric" value={float} onChange={e=>setFloat(e.target.value)} required/></label><button className="adr-primary" disabled={amount(float)===null}><Wallet size={18}/> Open demo till</button></form>}
   <div className="adr-grid">
    <section className="adr-panel"><div className="adr-panel-title"><h2><Package size={19}/> Products</h2><span>{matches.length} items</span></div>
     <form className="adr-search" onSubmit={e=>{e.preventDefault();const code=query.trim().toLowerCase();const found=products.find(p=>p.barcode===code||p.sku.toLowerCase()===code)||(matches.length===1?matches[0]:null);if(found&&state.open)add(found)}}><label htmlFor="demo-search">Scan barcode or search <kbd>F2</kbd></label><div><Barcode size={20}/><input id="demo-search" ref={search} placeholder="Try Rice or 10000001" value={query} onChange={e=>setQuery(e.target.value)} autoComplete="off"/><button type="submit" aria-label="Add matching product" disabled={!state.open}><Search size={18}/></button></div></form>
     <div className="adr-categories">{groups.map(g=><button key={g} type="button" aria-pressed={category===g} onClick={()=>setCategory(g)}>{g}</button>)}</div>
     <div className="adr-products">{matches.map(p=><button className="adr-product" key={p.sku} disabled={!state.open||state.stock[p.sku]<=(state.basket.find(l=>l.sku===p.sku)?.quantity||0)} onClick={()=>add(p)}><div className="adr-product-icon"><Package size={21}/><span>{state.stock[p.sku]} in stock</span></div><b>{p.name}</b><small>{p.barcode}</small><strong>{money(p.price)}</strong></button>)}</div>
     {!matches.length&&<p className="adr-empty">No products match your search.</p>}
    </section>
    <section className="adr-panel adr-basket"><div className="adr-panel-title"><h2><ShoppingCart size={19}/> Current basket</h2><button className="adr-text" disabled={!state.open||!state.basket.length} onClick={()=>{dispatch({type:'clear'});setTender('')}}>Clear basket</button></div>
     {state.basket.length===0?<div className="adr-empty"><ShoppingCart size={36}/><b>No products added</b><p>Scan or select a product after opening the till.</p></div>:<div className="adr-lines">{state.basket.map(l=>{const p=products.find(x=>x.sku===l.sku)!;return <div className="adr-line" key={l.sku}><div><b>{p.name}</b><small>{money(p.price)} each</small></div><div className="adr-qty"><button aria-label={'Decrease '+p.name} onClick={()=>dispatch({type:'quantity',sku:l.sku,quantity:l.quantity-1})}><Minus size={14}/></button><span>{l.quantity}</span><button aria-label={'Increase '+p.name} disabled={l.quantity>=state.stock[l.sku]} onClick={()=>dispatch({type:'quantity',sku:l.sku,quantity:l.quantity+1})}><Plus size={14}/></button></div><strong>{money(p.price*l.quantity)}</strong><button className="adr-text" aria-label={'Remove '+p.name} onClick={()=>dispatch({type:'quantity',sku:l.sku,quantity:0})}><Trash2 size={16}/></button></div>})}</div>}
     <div className="adr-total"><small>{state.basket.reduce((n,l)=>n+l.quantity,0)} units · Total payable</small><strong>{money(due)}</strong></div>
     <label className="adr-label" htmlFor="demo-tender">Fictional cash received</label><input id="demo-tender" inputMode="numeric" placeholder="Enter cash in UGX" value={tender} disabled={!state.open} onChange={e=>setTender(e.target.value)}/>
     <div className="adr-quick">{[5000,10000,20000,50000].map(n=><button key={n} disabled={!state.open} onClick={()=>setTender(String(n))}>{n.toLocaleString()}</button>)}</div>
     <div className="adr-change"><span>Change due</span><b>{cash!==null&&cash>=due&&due>0?money(cash-due):'—'}</b></div>
     <button className="adr-primary" disabled={!ready} onClick={pay}><Wallet size={19}/> Simulate cash payment <kbd>F12</kbd></button>
     <p className="adr-status" role="status">{state.notice}</p>
     {last&&<div className="adr-receipt"><h3><ReceiptText size={18}/> Training receipt {last.id}</h3><small>NOT A FISCAL RECEIPT</small><div>{last.lines.map(l=><p key={l.sku}><span>{products.find(p=>p.sku===l.sku)?.name} × {l.quantity}</span><b>{money(products.find(p=>p.sku===l.sku)!.price*l.quantity)}</b></p>)}</div><p><span>Total</span><b>{money(last.total)}</b></p><p><span>Cash / Change</span><b>{money(last.tender)} / {money(last.change)}</b></p></div>}
    </section>
   </div>
   <section className="adr-panel"><div className="adr-panel-title"><h2><ReceiptText size={19}/> Shift reconciliation</h2><button className="adr-text" onClick={()=>setShowReceipts(v=>!v)}>{showReceipts?'Hide':'View'} receipt history ({state.receipts.length})</button></div>
    {showReceipts&&<div className="adr-history">{state.receipts.length?state.receipts.map(r=><div key={r.id}><span>{r.id}</span><b>{money(r.total)}</b></div>):<p>No simulated receipts yet.</p>}</div>}
    {state.open&&<form className="adr-close" onSubmit={e=>{e.preventDefault();dispatch({type:'close',amount:counted})}}><label>Counted fictional cash (UGX)<input value={counted} onChange={e=>setCounted(e.target.value)} inputMode="numeric" placeholder={String(expected(state))} required/></label><button className="adr-primary" disabled={amount(counted)===null||state.basket.length>0}>Close training till</button></form>}
    {state.closing!==null&&<p>Expected {money(expected(state))} · Counted {money(state.closing)} · Variance {money(state.closing-expected(state))}</p>}
    {!showReset?<button className="adr-text adr-reset" onClick={()=>setShowReset(true)}><RotateCcw size={17}/> Reset demonstration</button>:<div className="adr-confirm"><p>Clear all fictional receipts, stock and till state?</p><button onClick={()=>{dispatch({type:'reset'});setTender('');setQuery('');setCategory('All');setCounted('');setShowReset(false);setShowReceipts(false)}}>Reset</button><button onClick={()=>setShowReset(false)}>Cancel</button></div>}
   </section>
   <footer>{brand.footer} · Training sandbox · No backend data is accessed.</footer>
  </div>
 </main>
}
