import { useState } from 'react'
import { readBackendPayload, errorMessage } from '../lib/api'
import type { Row } from '../lib/data'

const localDay=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
const show=(v:unknown)=>v===null||v===undefined||v===''?'—':String(v)
const columns=[['order_date','Order Date'],['settle_date','Settle Date'],['order_no','Order No.'],['bill_no','Bill No.'],['receipt_no','Receipt No.'],['charge_reference','Charge Reference'],['customer','Customer'],['pos','P.O.S'],['table_no','Table No.'],['cashier','Cashier'],['status','Status'],['total','Total (UGX)'],['total_basis','Basis'],['cash','Cash'],['card','Card'],['phone','Phone'],['credit_sale','Credit'],['room_charge','Room'],['event_charge','Event'],['house_use','House Use'],['meal_plan','Meal Plan'],['complimentary','Complimentary'],['refund','Refund'],['refund_date','Refund Date'],['journal_status','Journal'],['refund_journal','Refund Journal'],['recognized_net_before_refunds','Posted Net Before Refunds']]
const tillColumns=[['cashier','Cashier'],['pos','P.O.S'],['opened_at','Opened'],['closed_at','Closed'],['status','Status'],['opening_float','Opening Float'],['cash_sales','Cash Sales'],['cash_refunds','Cash Refunds'],['cash_deposits','Deposits'],['expected_cash','Expected'],['counted_cash','Counted'],['variance','Variance'],['receipt_count','Receipts'],['note','Handover Note']]
const itemColumns=[['item','Menu Item'],['quantity','Qty'],['unit_price','Unit Price'],['discount','Discount'],['line_total','Line Total'],['status','Status'],['kot','KOT'],['kitchen_note','Kitchen Note']]
const PAGE=50
function Table({rows,cols,onSelect,selected}:{rows:Row[];cols:string[][];onSelect?:(row:Row)=>void;selected?:string}){
 return <div className="fr-data-table"><table><thead><tr>{onSelect&&<th>Details</th>}{cols.map(([key,label])=><th key={key}>{label}</th>)}</tr></thead><tbody>{rows.map((row,i)=><tr key={String(row.id||i)}>{onSelect&&<td><button type="button" aria-pressed={selected===String(row.id)} onClick={()=>onSelect(row)}>View Order Details</button></td>}{cols.map(([key])=><td key={key}>{show(row[key])}</td>)}</tr>)}</tbody></table></div>
}
function printReceiptCopy(receipt:Row){
 const popup=window.open('','_blank','width=500,height=650')
 if(!popup)throw new Error('Allow pop-ups to print a receipt copy.')
 popup.opener=null
 const doc=popup.document
 doc.title='Internal cash receipt copy'
 const heading=doc.createElement('h2');heading.textContent='INTERNAL CASH RECEIPT — COPY';doc.body.append(heading)
 const fields=[['receipt_no','Receipt'],['business_date','Business date'],['check','Check'],['outlet','Outlet'],['gross','Gross UGX'],['net','Net UGX'],['tax','Tax UGX'],['tendered','Tendered UGX'],['change','Change UGX'],['journal_status','Journal'],['refund','Refund UGX'],['refund_date','Refund date'],['footer','Footer']]
 for(const [key,label] of fields){const p=doc.createElement('p');p.textContent=label+': '+show(receipt[key]);doc.body.append(p)}
 const notice=doc.createElement('p');notice.textContent='Not a fiscal tax invoice. Reprint does not record a payment.';doc.body.append(notice)
 popup.focus();popup.print()
}
export default function DetailedPOSSalesReport(){
 const [filters,setFilters]=useState({start:localDay().slice(0,7)+'-01',end:localDay(),view_by:'order',date_basis:'order',reference:'',outlet:'',cashier:'',customer:'',table:'',status:'all'})
 const [data,setData]=useState<Record<string,Row[]>>({})
 const [detail,setDetail]=useState<Record<string,Row[]>>({})
 const [selected,setSelected]=useState('')
 const [mode,setMode]=useState<'sales'|'cashiers'>('sales')
 const [loaded,setLoaded]=useState(false)
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [page,setPage]=useState(0)
 const update=(key:keyof typeof filters,value:string)=>{setFilters(old=>({...old,[key]:value}));setLoaded(false);setDetail({});setSelected('');setPage(0)}
 const load=async(next:'sales'|'cashiers')=>{
  setBusy(true);setError('');setLoaded(false);setDetail({});setSelected('');setPage(0);setMode(next)
  try{
   const query=new URLSearchParams(Object.entries(filters).filter(([,v])=>v!==''))
   if(next==='cashiers')for(const key of ['reference','customer','table','status'])query.delete(key)
   setData(await readBackendPayload('financial-reports/'+(next==='sales'?'pos-sales':'pos-cashiers')+'?'+query.toString()));setLoaded(true)
  }catch(e){setError(errorMessage(e))}finally{setBusy(false)}
 }
 const inspect=async(row:Row)=>{
  if(busy)return
  setBusy(true);setError('');setDetail({});setSelected(String(row.id))
  try{setDetail(await readBackendPayload('financial-reports/pos-sales/'+encodeURIComponent(String(row.id))+'/details'))}catch(e){setError(errorMessage(e))}finally{setBusy(false)}
 }
 const rows=loaded?data[mode==='sales'?'pos_sales':'pos_cashier_report']||[]:[]
 const cols=mode==='sales'?columns:tillColumns
 const exportCsv=()=>{
  const quote=(v:unknown)=>'"'+show(v).replace(/^[\s\u0000-\u001f]*[=+@-]/,"'$&").replace(/"/g,'""')+'"'
  const csv=[cols.map(([,label])=>quote(label)).join(','),...rows.map(row=>cols.map(([key])=>quote(row[key])).join(','))].join('\n')
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download='pos-'+mode+'-'+filters.start+'-'+filters.end+'.csv';link.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000)
 }
 return <section className="fr-pos-sales">
  <header><h2>Combined P.O.S Sales Report</h2><p>Order, bill and native receipt records · UGX</p></header>
  <div className="fr-controls">
   <label>View By<select value={filters.view_by} disabled={busy} onChange={e=>update('view_by',e.target.value)}><option value="order">Order No.</option><option value="bill">Bill No. (check reference)</option><option value="receipt">Receipt No.</option></select></label>
   <label>Date basis<select disabled={busy||filters.view_by==='receipt'} value={filters.view_by==='receipt'?'settlement':filters.date_basis} onChange={e=>update('date_basis',e.target.value)}><option value="order">Order date</option><option value="settlement">Settle date</option></select></label>
   <label>Date From<input type="date" disabled={busy} value={filters.start} onChange={e=>update('start',e.target.value)}/></label>
   <label>To<input type="date" disabled={busy} value={filters.end} onChange={e=>update('end',e.target.value)}/></label>
   <label>Select P.O.S<select disabled={busy} value={filters.outlet} onChange={e=>update('outlet',e.target.value)}><option value="">All property outlets</option>{(data.pos_outlets||[]).map(o=><option key={String(o.id)} value={String(o.id)}>{show(o.name)}</option>)}</select></label>
   <label>Cashier<select disabled={busy} value={filters.cashier} onChange={e=>update('cashier',e.target.value)}><option value="">All cashiers</option>{(data.pos_cashiers||[]).map(o=><option key={String(o.id)} value={String(o.id)}>{show(o.name)}</option>)}</select></label>
   <label>Reference<input disabled={busy} maxLength={100} value={filters.reference} onChange={e=>update('reference',e.target.value)}/></label>
   <label>Customer Name<input disabled={busy} maxLength={180} value={filters.customer} onChange={e=>update('customer',e.target.value)}/></label>
   <label>Table No.<input disabled={busy} maxLength={60} value={filters.table} onChange={e=>update('table',e.target.value)}/></label>
   <label>Status<select disabled={busy} value={filters.status} onChange={e=>update('status',e.target.value)}>{['all','open','settled','void'].map(s=><option key={s}>{s}</option>)}</select></label>
   <button type="button" disabled={busy} onClick={()=>void load('sales')}>{busy?'Loading…':'Search'}</button>
   <button type="button" disabled={busy} onClick={()=>void load('cashiers')}>Cashiers Report</button>
   <button type="button" disabled={busy||!rows.length} onClick={exportCsv}>Export CSV</button>
   <button type="button" disabled={busy||!rows.length} onClick={()=>window.print()}>Print Report</button>
  </div>
  <p className="fr-reconciliation-note">Load a report to populate outlet and cashier selectors. Bill numbers use check references; card and phone are unavailable until electronic settlement is implemented. Draft orders and internal consumption are not revenue.</p>
  {error&&<p role="alert" className="fr-error">{error}</p>}
  {loaded&&<><h3>{mode==='sales'?'Combined P.O.S Sales':'Cashiers Report'}</h3>{data.notices?.map((n,i)=><p key={i} className="fr-reconciliation-note">{show(n.label)}</p>)}{rows.length?<><Table rows={rows.slice(page*PAGE,(page+1)*PAGE)} cols={cols} onSelect={mode==='sales'&&!busy?row=>void inspect(row):undefined} selected={selected}/><div className="fr-pos-pages"><button type="button" disabled={busy||page===0} onClick={()=>setPage(p=>p-1)}>Previous</button><span>{page*PAGE+1}–{Math.min((page+1)*PAGE,rows.length)} of {rows.length}</span><button type="button" disabled={busy||(page+1)*PAGE>=rows.length} onClick={()=>setPage(p=>p+1)}>Next</button></div></>:<p>No matching records.</p>}</>}
  {!!detail.order?.length&&<article className="fr-document"><h3>View Order Details · {show(detail.order[0].order_no)}</h3><p>{show(detail.order[0].status)} · {show(detail.order[0].total_basis)} · UGX {show(detail.order[0].total)}</p><Table rows={detail.items||[]} cols={itemColumns}/>{!!detail.receipt?.length&&<button type="button" disabled={busy} onClick={()=>{try{printReceiptCopy(detail.receipt[0])}catch(e){setError(errorMessage(e))}}}>Print Receipt Copy</button>}</article>}
 </section>
}
