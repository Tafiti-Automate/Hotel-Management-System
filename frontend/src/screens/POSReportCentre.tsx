import { useEffect, useState } from 'react'
import { downloadBackendFile, errorMessage, readBackendPayload } from '../lib/api'
import { Icon } from '../components/Icon'
import { reportingToday } from '../features/shared/profitabilityPeriod'

type Column=[string,string,'text'|'money'|'quantity'|'integer']
type Report={id:string;title:string;group:string;columns:Column[];notice:string;available:boolean;current:boolean}
type Catalogue={reports:Report[];outlets:{id:string;name:string}[]}
type Result={report:Report;scope:string;rows:Record<string,string|number|null>[];totals:Record<string,string>}
type Details=Record<string,Record<string,string|number|null>[]>
const root='financial-reports/pos-report-centre'
const format=(value:unknown,kind:Column[2])=>value==null?'—':kind==='text'?String(value):Number(value).toLocaleString('en-UG',{minimumFractionDigits:kind==='money'?2:0,maximumFractionDigits:kind==='quantity'?4:kind==='money'?2:0})
export default function POSReportCentre(){
 const [catalog,setCatalog]=useState<Catalogue>({reports:[],outlets:[]})
 const [search,setSearch]=useState('')
 const [selected,setSelected]=useState('')
 const [start,setStart]=useState(()=>reportingToday().slice(0,7)+'-01')
 const [end,setEnd]=useState(reportingToday)
 const [outlet,setOutlet]=useState('')
 const [result,setResult]=useState<Result|null>(null)
 const [details,setDetails]=useState<Details|null>(null)
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [page,setPage]=useState(0)
 const [loading,setLoading]=useState(true)
 const [attempt,setAttempt]=useState(0)
 useEffect(()=>{let active=true;setLoading(true);setError('');void readBackendPayload<Catalogue>(root).then(data=>{if(active)setCatalog(data)}).catch(e=>{if(active)setError(errorMessage(e))}).finally(()=>{if(active)setLoading(false)});return()=>{active=false}},[attempt])
 const meta=catalog.reports.find(r=>r.id===selected)
 const matching=catalog.reports.filter(r=>[r.title,r.group,r.notice].join(' ').toLowerCase().includes(search.trim().toLowerCase()))
 const groups=Array.from(new Set(matching.map(r=>r.group)))
 const invalidate=()=>{setResult(null);setDetails(null);setPage(0);setError('')}
 const drillDown=async(id:string)=>{setBusy(true);setDetails(null);setError('');try{setDetails(await readBackendPayload<Details>('financial-reports/pos-sales/'+encodeURIComponent(id)+'/details'))}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 const propertyWide=['members','member-payments','member-debtors','delivery-client'].includes(selected)
 const query=(output_format='json')=>new URLSearchParams({start:selected==='member-debtors'?end:start,end,...(outlet&&!propertyWide?{outlet}:{}),output_format}).toString()
 const generate=async()=>{
   if(!meta?.available||busy)return
   setBusy(true);invalidate()
   try{setResult(await readBackendPayload<Result>(root+'/'+meta.id+'?'+query()))}catch(e){setError(errorMessage(e))}finally{setBusy(false)}
 }
 const download=async(fmt:'xlsx'|'pdf')=>{
   if(!result||busy)return
   setBusy(true);setError('')
   try{await downloadBackendFile(root+'/'+result.report.id+'?'+query(fmt),'pos-'+result.report.id+'.'+fmt)}catch(e){setError(errorMessage(e))}finally{setBusy(false)}
 }
 const print=()=>{
   if(!result)return
   const win=window.open('','_blank');if(!win){setError('Allow pop-ups to print this report.');return}
   const d=win.document;d.title=result.report.title
   const style=d.createElement('style');style.textContent='@page{size:A4 landscape;margin:10mm}body{font:11px Arial;color:#18392e}table{border-collapse:collapse;width:100%}thead{display:table-header-group}th,td{border:1px solid #aebfb7;padding:5px;text-align:left;overflow-wrap:anywhere}th{background:#e5eee9}tr{break-inside:avoid}.number{text-align:right;font-variant-numeric:tabular-nums}';d.head.append(style)
   for(const [tag,value] of [['h1',result.report.title],['p',result.scope],['p',result.report.notice]]){const node=d.createElement(tag);node.textContent=value;d.body.append(node)}
   const table=d.createElement('table');const header=table.createTHead().insertRow();for(const [,label,kind] of result.report.columns){const th=d.createElement('th');th.textContent=label;if(kind!=='text')th.className='number';header.append(th)}
   const body=table.createTBody();for(const row of result.rows){const tr=body.insertRow();for(const [key,,kind] of result.report.columns){const td=tr.insertCell();td.textContent=format(row[key],kind);if(kind!=='text')td.className='number'}}
   if(Object.keys(result.totals).length){const tr=table.createTFoot().insertRow();for(const [i,[key,,kind]] of result.report.columns.entries()){const td=tr.insertCell();td.textContent=i===0?'TOTAL':key in result.totals?format(result.totals[key],kind):'';td.style.fontWeight='bold';if(kind!=='text')td.className='number'}}
   d.body.append(table);win.focus();win.print()
 }
 return <section className="enterprise-workspace tafiti-report-center">
  <header className="tafiti-report-center-header"><div className="tafiti-report-center-heading"><span className="tafiti-report-center-icon"><Icon name="point_of_sale" size={24}/></span><div><h1>Point of Sale Reports</h1><p>Property-scoped sales, settlement, cost and operational evidence.</p><div className="tafiti-report-center-meta">{catalog.reports.filter(r=>r.available).length} available reports · {catalog.reports.filter(r=>!r.available).length} workflow gaps</div></div></div>
  <div className="tafiti-report-search"><Icon name="search" size={16}/><input aria-label="Search POS reports" placeholder="Search POS reports..." value={search} onChange={e=>setSearch(e.target.value)}/></div></header>
  {error&&<p className="fr-error" role="alert">{error}</p>}
  {loading?<p role="status">Loading report catalogue…</p>:!catalog.reports.length?<button className="mc-secondary" onClick={()=>setAttempt(x=>x+1)}>Retry catalogue</button>:null}
  {meta&&<section className="fr-workspace" style={{marginBottom:20}}><header className="fr-heading"><div><span>{meta.group}</span><h2>{meta.title}</h2><p>{meta.notice}</p></div><button className="mc-secondary" disabled={busy} onClick={()=>{setSelected('');invalidate()}}>Close report</button></header>
  {!meta.available?<p className="fr-reconciliation-note">Operational workflow required before reporting is enabled.</p>:<>
  <div className="fr-controls">
   {!meta.current&&<>{selected!=='member-debtors'&&<label>From<input type="date" value={start} disabled={busy} onChange={e=>{setStart(e.target.value);invalidate()}}/></label>}<label>{selected==='member-debtors'?'As of':'To'}<input type="date" value={end} disabled={busy} onChange={e=>{setEnd(e.target.value);invalidate()}}/></label></>}
   {!propertyWide&&<label>POS outlet<select value={outlet} disabled={busy} onChange={e=>{setOutlet(e.target.value);invalidate()}}><option value="">All property outlets</option>{catalog.outlets.map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></label>}
   <button className="fr-load-primary" disabled={busy||!end||(selected!=='member-debtors'&&(!start||start>end))} onClick={()=>void generate()}>{busy?'Working…':'Generate report'}</button>
   <button disabled={busy||!result} onClick={()=>void download('xlsx')}>Excel (.xlsx)</button><button disabled={busy||!result} onClick={()=>void download('pdf')}>PDF</button><button disabled={busy||!result} onClick={print}>Print report</button>
  </div>
  {result&&<><p className="fr-reconciliation-note">{result.scope} · {result.rows.length.toLocaleString()} records. Exports query the current filtered records; print uses the loaded report.</p>
  {result.rows.length?<><div className="fr-data-table"><table><thead><tr>{meta.columns.map(([key,label,kind])=><th key={key} style={{textAlign:kind==='text'?'left':'right'}}>{label}</th>)}</tr></thead><tbody>{result.rows.slice(page*50,(page+1)*50).map((row,i)=><tr key={i}>{meta.columns.map(([key,,kind])=><td key={key} style={kind==='text'?undefined:{textAlign:'right',fontVariantNumeric:'tabular-nums',whiteSpace:'nowrap'}}>{key==='check'&&row.check_id?<button className="mc-secondary" disabled={busy} onClick={()=>void drillDown(String(row.check_id))}>{format(row[key],kind)}</button>:format(row[key],kind)}</td>)}</tr>)}</tbody>{Object.keys(result.totals).length>0&&<tfoot><tr>{meta.columns.map(([key,,kind],i)=><td key={key} style={{fontWeight:700,textAlign:kind==='text'?'left':'right'}}>{i===0?'TOTAL':key in result.totals?format(result.totals[key],kind):''}</td>)}</tr></tfoot>}</table></div><div className="mc-decision-bar"><button className="mc-secondary" disabled={!page} onClick={()=>setPage(p=>p-1)}>Previous</button><span>Page {page+1} of {Math.ceil(result.rows.length/50)}</span><button className="mc-secondary" disabled={(page+1)*50>=result.rows.length} onClick={()=>setPage(p=>p+1)}>Next</button></div></>:<p role="status">No matching records in the selected scope.</p>}</>}
  {details&&<section className="fr-document"><header><h3>Supporting POS transaction</h3><button className="mc-secondary" onClick={()=>setDetails(null)}>Close details</button></header>{(['order','receipt','items'] as const).map(group=>{const rows=details[group]||[];const keys=Object.keys(rows[0]||{});return rows.length?<div key={group}><h4>{group}</h4><div className="fr-data-table"><table><thead><tr>{keys.map(key=><th key={key}>{key.replace(/_/g,' ')}</th>)}</tr></thead><tbody>{rows.map((row,i)=><tr key={i}>{keys.map(key=><td key={key}>{String(row[key]??'—')}</td>)}</tr>)}</tbody></table></div></div>:null})}</section>}
  </>}</section>}
  <div className="tafiti-report-groups">{groups.map(group=><article className="tafiti-report-group-card" key={group}><div className="tafiti-report-group-header"><span className="tafiti-report-group-icon"><Icon name="bar_chart" size={18}/></span><h3>{group}</h3></div><div>{matching.filter(r=>r.group===group).map(r=><button type="button" key={r.id} disabled={busy} className="tafiti-report-link" aria-pressed={selected===r.id} onClick={()=>{setSelected(r.id);setStart(reportingToday().slice(0,7)+'-01');setEnd(reportingToday());invalidate()}}><span className="tafiti-report-link-copy"><strong>{r.title}</strong><small>{r.available?r.current?'Current master data':'Generate report':'Workflow required'}</small></span><span className="tafiti-report-link-open">{r.available?'Open':'Details'} <Icon name="arrow_forward" size={13}/></span></button>)}</div></article>)}</div>
  {!loading&&catalog.reports.length>0&&!matching.length&&<p>No reports match your search.</p>}
 </section>
}
