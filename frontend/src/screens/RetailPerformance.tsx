import { OperationalHeader } from '../components/OperationalWorkspace'
import {useEffect,useState,useRef} from 'react'
import ProcurementNextActions from '../components/ProcurementNextActions'
import RetailTillControl from '../components/RetailTillControl'
import {Banknote, RotateCcw, TrendingUp, Percent, ReceiptText, ShoppingBasket, Boxes, Wallet, CalendarDays, TriangleAlert, ChartNoAxesColumnIncreasing} from 'lucide-react'
import {readBackendPayload,captureSessionGuard,errorMessage} from '../lib/api'
import './retail-preview.css'
import './retail-checkout.css'
type TradingRow={id:string;name:string;transactions:number;gross:string;refunds:string;net_cash:string}
type Result={stores:{id:string;name:string}[];start:string;end:string;transactions:number;gross:string;refunds:string;net_revenue:string;net_tax:string;cogs:string;gross_profit:string;gross_margin:string|null;average_basket:string|null;days:{date:string;gross:string;refunds:string;transactions:number}[];posting:{source:string;status:string;amount:string;count:number}[];stock_value:string;unvalued_balances:number;expired_lots:number;near_expiry_lots:number;expiry_rows:{item:string;store:string;batch:string;expiry:string;remaining:string}[];notice:string;cashiers?:TradingRow[];outlets?:TradingRow[];products?:{id:string;sku:string;name:string;gross:string;base_quantity:string}[];categories?:{name:string;gross:string}[];product_notice?:string}
const fmt=(v:string|null)=>v==null?'—':Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
function TradingTable({title,rows}:{title:string;rows:TradingRow[]}){
 return <section className="rp-panel"><h2>{title}</h2><div className="rp-table"><table><thead><tr><th>Name</th><th>Receipts</th><th>Gross sales</th><th>Refunds</th><th>Net cash sales</th></tr></thead><tbody>{rows.map(r=><tr key={r.id}><td>{r.name}</td><td>{r.transactions}</td><td>{fmt(r.gross)}</td><td>{fmt(r.refunds)}</td><td>{fmt(r.net_cash)}</td></tr>)}</tbody></table>{!rows.length&&<p>No transactions for this period.</p>}</div><small>Up to 100 entries, ranked by net registered cash sales (UGX).</small></section>
}
export default function RetailPerformance(){
 const [data,setData]=useState<Result|null>(null),[store,setStore]=useState(''),[start,setStart]=useState(''),[end,setEnd]=useState(''),[loading,setLoading]=useState(true),[error,setError]=useState('')
 const seq=useRef(0)
 const load=async()=>{const id=++seq.current,valid=captureSessionGuard();setLoading(true);setError('')
  try{const q=new URLSearchParams();if(store)q.set('store',store);if(start)q.set('start',start);if(end)q.set('end',end);const r=await readBackendPayload<Result>('retail-performance?'+q)
   if(valid()&&id===seq.current){setData(r);setStart(r.start);setEnd(r.end)}}catch(e){if(valid()&&id===seq.current){setData(null);setError(errorMessage(e))}}finally{if(valid()&&id===seq.current)setLoading(false)}}
 useEffect(()=>{void load();return()=>{seq.current++}},[])
 const max=Math.max(1,...(data?.days||[]).map(d=>Number(d.gross)))
 const currency=(v:string|null)=>v===null?'—':'UGX '+fmt(v)
 const metrics=data?[
  {label:'Gross sales',value:currency(data.gross),icon:Banknote},
  {label:'Refunds',value:currency(data.refunds),icon:RotateCcw},
  {label:'Net revenue',value:currency(data.net_revenue),icon:Wallet},
  {label:'Gross profit',value:currency(data.gross_profit),icon:TrendingUp},
  {label:'Gross margin',value:data.gross_margin===null?'—':fmt(data.gross_margin)+'%',icon:Percent},
  {label:'Receipts',value:String(data.transactions),icon:ReceiptText},
  {label:'Average basket',value:currency(data.average_basket),icon:ShoppingBasket},
  {label:'Current stock value',value:currency(data.stock_value),icon:Boxes},
 ]:[]
 const categoryMax=Math.max(1,...(data?.categories||[]).map(c=>Number(c.gross)))
 return <section className="retail-preview retail-live retail-performance">
  <OperationalHeader className="rp-pagehead" area="Retail / Management" title="Sales dashboard" icon="bar_chart" description="Trading performance, gross margin and stock health" actions={<span className="rp-status is-neutral"><CalendarDays size={15}/>{data?data.start+' – '+data.end:'Reporting period'}</span>}/>
  <RetailTillControl />
  <ProcurementNextActions />
  <form className="rp-panel" onSubmit={e=>{e.preventDefault();void load()}}><div className="rc-toolbar"><label>Outlet<select value={store} onChange={e=>setStore(e.target.value)}><option value="">All assigned property outlets</option>{data?.stores.map(s=><option value={s.id} key={s.id}>{s.name}</option>)}</select></label><label>From<input type="date" value={start} onChange={e=>setStart(e.target.value)}/></label><label>To<input type="date" value={end} onChange={e=>setEnd(e.target.value)}/></label><button className="rp-primary" disabled={loading}>Apply filters</button></div></form>
  {error&&<p role="alert" className="rc-error">{error}</p>}{loading&&<p role="status" className="rp-alert">Loading authorized retail data…</p>}
  {data&&!loading&&<>
   <div className="rp-metrics">{metrics.map(({label,value,icon:MetricIcon})=><article className="rp-panel rp-metric" key={label}><div className="rp-metric-label"><small>{label}</small><span className="rp-metric-icon"><MetricIcon size={19}/></span></div><strong>{value}</strong></article>)}</div>
   <div className="rp-analytics-grid">
    <section className="rp-panel"><div className="rp-heading"><h2><ChartNoAxesColumnIncreasing size={19}/> Daily sales</h2><small>UGX · before refunds</small></div><div className="rp-chart-list">{data.days.map(d=><div key={d.date}><div className="rp-chart-row"><span className="rp-chart-label" title={d.date}>{d.date.slice(5)}</span><div className="rp-chart-track" role="presentation"><span style={{width:Math.min(100,Number(d.gross)/max*100)+'%'}}/></div><b>{fmt(d.gross)}</b></div><small>{d.transactions} receipts · refunds {fmt(d.refunds)}</small></div>)}{!data.days.length&&<p>No daily transactions in this period.</p>}</div></section>
    <section className="rp-panel"><div className="rp-heading"><h2><TriangleAlert size={19}/> Stock expiry watch</h2><small>Current stock</small></div><div className="rp-expiry-stats"><div className="rp-expiry-stat is-danger"><small>Expired / on date</small><strong>{data.expired_lots}</strong></div><div className="rp-expiry-stat is-warning"><small>Due within 14 days</small><strong>{data.near_expiry_lots}</strong></div></div><p>{data.unvalued_balances} unvalued positive stock balances excluded from valuation.</p><div className="rp-table"><table><thead><tr><th>Product</th><th>Outlet</th><th>Batch</th><th>Expiry</th><th>Remaining</th></tr></thead><tbody>{data.expiry_rows.map((b,i)=><tr key={i}><td>{b.item}</td><td>{b.store}</td><td>{b.batch}</td><td>{b.expiry}</td><td>{b.remaining}</td></tr>)}</tbody></table></div><small>First 100 expiry rows, earliest date first.</small></section>
   </div>
   {data.product_notice&&<div className="rp-analytics-grid">
    <section className="rp-panel"><h2>Best-selling products</h2><p>{data.product_notice}</p><div className="rp-table"><table><thead><tr><th>Product / SKU</th><th>Base units sold</th><th>Gross sales (UGX)</th></tr></thead><tbody>{(data.products||[]).map(p=><tr key={p.id}><td><strong>{p.name}</strong><small>{p.sku}</small></td><td>{Number(p.base_quantity).toLocaleString('en-UG',{maximumFractionDigits:4})}</td><td>{fmt(p.gross)}</td></tr>)}</tbody></table></div>{!data.products?.length&&<p>No product sales in this period.</p>}<small>Top 25 products, before returns.</small></section>
    <section className="rp-panel"><div className="rp-heading"><h2>Sales by current category</h2><small>UGX</small></div><div className="rp-chart-list">{(data.categories||[]).map(c=><div key={c.name}><div className="rp-heading"><strong>{c.name}</strong><b>{fmt(c.gross)}</b></div><div className="rp-chart-track" role="presentation"><span style={{width:Math.min(100,Number(c.gross)/categoryMax*100)+'%'}}/></div></div>)}{!data.categories?.length&&<p>No category sales in this period.</p>}</div><small>Top 50 categories, before returns.</small></section>
   </div>}
   <div className="rp-trading-grid">{data.outlets&&<TradingTable title="Outlet performance" rows={data.outlets}/>} {data.cashiers&&<TradingTable title="Cashier performance (original till)" rows={data.cashiers}/>}</div>
   <section className="rp-panel"><h2>Accounting evidence by status</h2><p>Net tax {fmt(data.net_tax)} · COGS {fmt(data.cogs)}. Do not add these figures to posted trial balance totals.</p><div className="rp-table"><table><thead><tr><th>Source</th><th>Journal status</th><th>Count</th><th>UGX</th></tr></thead><tbody>{data.posting.map(p=><tr key={p.source+p.status}><td>{p.source}</td><td>{p.status}</td><td>{p.count}</td><td>{fmt(p.amount)}</td></tr>)}</tbody></table></div></section>
   <p className="rp-alert">{data.notice}</p>
  </>}
 </section>
}
