import { OperationalHeader } from '../components/OperationalWorkspace'
import {useCallback,useEffect,useRef,useState} from 'react'
import {Barcode,Search,Printer,Plus,Trash2,CheckCircle2,ChevronLeft,ChevronRight,ScanLine,Tag} from 'lucide-react'
import {readBackendPayload,createBackendRecord,captureSessionGuard,errorMessage} from '../lib/api'
import {useApp} from '../state/AppContext'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import {MAX_LABELS,queueKey,quantityTotal,validQueue,priceText,barHeight,printLabelBatch,type LabelLine,type Label,type LabelBatch} from '../features/shared/retailLabels'
import './retail-preview.css'
import './retail-labels.css'
import './retail-modern.css'

type Option={id:string;name:string}
type Code={code:string;kind:'registered'|'internal'}
type Offer={id:string;name:string;sku:string;unit:string;active:boolean;barcodes:string[];barcode_details?:Code[]}
type Result={stores:Option[];results:Offer[];count:number}
type QueueLine=LabelLine&{name:string;unit:string}
const codesFor=(o:Offer):Code[]=>o.barcode_details??o.barcodes.map(code=>({code,kind:'registered'}))
function LabelCard({label,batch}:{label:Label;batch:LabelBatch}){
 return <div className="bl-preview-item">
  <div className="bl-paper" style={{width:batch.width_mm+'mm',height:batch.height_mm+'mm'}}>
   <span className="bl-outlet">{batch.store}</span><strong className="bl-product">{label.name}</strong>
   <span className="bl-unit">{label.unit}{label.price!==null?' · '+priceText(label.price):''}</span>
   <svg role="img" aria-label={'Barcode '+label.code} viewBox={'0 0 '+label.modules+' 1'} preserveAspectRatio="none" shapeRendering="crispEdges" width={label.width_mm+'mm'} height={barHeight(batch.height_mm)+'mm'}>{label.bars.map(bar=><rect key={bar.x} x={bar.x} y={0} width={bar.width} height={1} fill="#000"/>)}</svg>
   <span className="bl-code">{label.code}</span>
  </div>
  <small>{label.quantity} {label.quantity===1?'copy':'copies'}</small>
 </div>
}
export default function RetailBarcodeCentre(){
 const app=useApp(),editor=app.user.role.trim().toLowerCase()==='cost controller'&&!app.user.isSuperuser
 const [store,setStore]=useState(''),[q,setQ]=useState(''),[page,setPage]=useState(0)
 const [result,setResult]=useState<Result|null>(null),[loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [target,setTarget]=useState<Offer|null>(null),[barcode,setBarcode]=useState(''),[choice,setChoice]=useState<Record<string,string>>({})
 const [queue,setQueue]=useState<QueueLine[]>([]),[size,setSize]=useState('50x30'),[price,setPrice]=useState(false),[batch,setBatch]=useState<LabelBatch|null>(null)
 const seq=useRef(0),lock=useRef(false),entry=useRef<HTMLInputElement>(null),previewPanel=useRef<HTMLDivElement>(null)
 const load=useCallback(async()=>{
  const id=++seq.current,current=captureSessionGuard();setLoading(true)
  try{
   const data=await readBackendPayload<Result>('retail-catalogue/?'+new URLSearchParams({store,q,offset:String(page*50)}))
   if(current()&&id===seq.current){setResult(data);if(!store&&data.stores.length===1)setStore(data.stores[0].id)}
  }catch(e){if(current()&&id===seq.current){setError(errorMessage(e));setResult(null)}}finally{if(current()&&id===seq.current)setLoading(false)}
 },[store,q,page])
 useEffect(()=>{const timer=setTimeout(()=>void load(),q?250:0);return()=>{clearTimeout(timer);seq.current++}},[load,q])
 const total=quantityTotal(queue)
 const updateQueue=(next:QueueLine[])=>{setQueue(next);setBatch(null)}
 const changeStore=(value:string)=>{seq.current++;setStore(value);setPage(0);setResult(null);setTarget(null);setBarcode('');setChoice({});updateQueue([]);setError('');setNotice('')}
 const run=async(work:(current:()=>boolean)=>Promise<void>)=>{
  if(!editor||lock.current)return
  lock.current=true;setBusy(true);setError('');setNotice('')
  const current=captureSessionGuard()
  try{await work(current)}catch(e){if(current())setError(errorMessage(e))}finally{lock.current=false;if(current())setBusy(false)}
 }
 const register=()=>run(async current=>{
  if(!target||!barcode.trim())return
  const code=barcode.trim()
  await createBackendRecord('retail-catalogue/'+target.id+'/barcodes',{barcodes:[code]})
  if(current()){setChoice(v=>({...v,[target.id]:code}));setBarcode('');setTarget(null);setNotice('Barcode registered. It is now available for checkout and printing.');await load()}
 })
 const generate=(offer:Offer)=>run(async current=>{
  const response=await createBackendRecord('retail-catalogue/internal-barcodes',{store,offer_ids:[offer.id]}) as unknown as {results:Code[]}
  if(current()){setChoice(v=>({...v,[offer.id]:response.results[0].code}));setNotice('Internal barcode ready: '+response.results[0].code);await load()}
 })
 const selectedCode=(o:Offer)=>{const codes=codesFor(o);return codes.find(c=>c.code===choice[o.id])?.code??codes.find(c=>c.kind==='internal')?.code??codes[0]?.code??''}
 const add=(o:Offer)=>{
  const code=selectedCode(o);if(!code||total>=MAX_LABELS)return
  const next={offer:o.id,code,quantity:1,name:o.name,unit:o.unit}
  const key=queueKey(next);updateQueue(queue.some(l=>queueKey(l)===key)?queue.map(l=>queueKey(l)===key?{...l,quantity:l.quantity+1}:l):[...queue,next])
 }
 const addShown=()=>{
  const existing=new Set(queue.map(queueKey))
  const candidates=(result?.results??[]).filter(o=>o.active&&selectedCode(o)).map(o=>({offer:o.id,code:selectedCode(o),quantity:1,name:o.name,unit:o.unit}))
  const next=candidates.filter(line=>!existing.has(queueKey(line)))
  if(total+next.length>MAX_LABELS){setError('The print queue accepts at most 200 labels. Remove some copies first.');return}
  updateQueue([...queue,...next])
 }
 const preview=()=>run(async current=>{
  setBatch(null)
  const data=await createBackendRecord('retail-catalogue/labels/preview',{store,label_size:size,include_price:price,labels:queue.map(({offer,code,quantity})=>({offer,code,quantity}))}) as unknown as LabelBatch
  if(current()){setBatch(data);setTimeout(()=>{if(current())previewPanel.current?.scrollIntoView({block:'nearest'})},0)}
 })
 if(!editor)return <section className="retail-preview"><div className="rp-panel"><h1>Barcode & labels</h1><p>This centre requires an assigned Cost Controller account.</p></div></section>
 return <section className="retail-preview barcode-centre">
  <OperationalHeader className="rp-pagehead" area="Retail / Catalogue" title="Barcode & label management" icon="qr_code_scanner" description="Register package barcodes, assign internal codes and print product labels." actions={<span className="rp-count"><Tag size={15}/> {total} labels queued</span>}/>
  {error&&!target&&<div role="alert" className="rp-alert bl-error">{error}</div>}
  {notice&&<div role="status" className="rp-success bl-notice"><CheckCircle2 size={17}/>{notice}</div>}
  <div className="rp-panel bl-filters">
   <label>Outlet<select value={store} disabled={busy} onChange={e=>changeStore(e.target.value)}><option value="">Select outlet</option>{result?.stores.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
   <label>Find a product<div className="bl-search"><Search size={17}/><input aria-label="Search products by name, SKU or barcode" value={q} placeholder="Product name, SKU or barcode" disabled={busy||!store} onChange={e=>{seq.current++;setQ(e.target.value);setPage(0)}}/></div></label>
   <button disabled={busy||loading} onClick={()=>void load()}>Refresh</button>
  </div>
  {target&&<FrontOfficeDialog title="Register package barcode" subtitle={target.name+' · '+target.unit+' · '+target.sku} busy={busy} onClose={()=>{setTarget(null);setBarcode('');setError('')}} footer={<><button type="button" disabled={busy} onClick={()=>{setTarget(null);setBarcode('');setError('')}}>Cancel</button><button form="retail-barcode-centre-form" className="rp-primary" disabled={busy||!barcode.trim()} type="submit"><Barcode size={16}/> Register barcode</button></>}>
   {error&&<p role="alert" className="rp-alert">{error}</p>}<form id="retail-barcode-centre-form" className="bl-form" onSubmit={e=>{e.preventDefault();void register()}}><label>Manufacturer or package barcode<input data-dialog-initial-focus ref={entry} value={barcode} onChange={e=>setBarcode(e.target.value)} maxLength={100} placeholder="Scan or type the code exactly as printed" autoComplete="off" disabled={busy}/></label></form>
   <small>Scan the existing package barcode. Leading zeros and the selling unit are preserved. Do not allocate the same code to a different product.</small>
  </FrontOfficeDialog>}
  <div className="rp-panel">
   <header><h2><Barcode size={19}/> Product barcodes</h2><div className="bl-actions"><span className="rp-count">{result?.count??0} selling units</span><button disabled={busy||loading||!store||!result?.results.some(o=>o.active&&selectedCode(o))||total>=MAX_LABELS} onClick={addShown}><Plus size={15}/> Queue all shown</button></div></header>
   {loading?<p role="status">Loading selling units…</p>:!store?<p>Select a supermarket outlet to manage labels.</p>:!result?.results.length?<p>No matching products found.</p>:<div className="rp-table bl-table"><table><thead><tr><th>Product / selling unit</th><th>Registered barcodes</th><th>Label barcode</th><th>Actions</th></tr></thead><tbody>{result.results.map(o=>{
    const codes=codesFor(o),internal=codes.find(c=>c.kind==='internal')
    return <tr key={o.id}><td data-label="Product"><strong>{o.name}</strong><small>{o.sku} · {o.unit}{!o.active?' · Inactive':''}</small></td><td data-label="Registered barcodes">{codes.length?codes.map(c=><div className="bl-alias" key={c.code}><code>{c.code}</code><span className={c.kind==='internal'?'bl-internal':'bl-registered'}>{c.kind==='internal'?'Internal':'Registered'}</span></div>):<small>No barcode</small>}</td>
    <td data-label="Label barcode"><select aria-label={'Label barcode for '+o.name} disabled={busy||!o.active||!codes.length} value={selectedCode(o)} onChange={e=>setChoice(v=>({...v,[o.id]:e.target.value}))}>{!codes.length&&<option value="">No code</option>}{codes.map(c=><option key={c.code} value={c.code}>{c.code}</option>)}</select></td>
    <td data-label="Actions"><div className="bl-actions"><button disabled={busy||!o.active} onClick={()=>{setTarget(o);setBarcode('')}}><ScanLine size={15}/> Register</button><button disabled={busy||!o.active||Boolean(internal)||codes.length>=20} onClick={()=>void generate(o)}><Barcode size={15}/> {internal?'Internal assigned':'Generate internal'}</button><button className="rp-primary" disabled={busy||!o.active||!codes.length||total>=MAX_LABELS} onClick={()=>add(o)}><Plus size={15}/> Add label</button></div></td></tr>
   })}</tbody></table></div>}
   <div className="bl-pagination"><button disabled={busy||loading||page===0} onClick={()=>{seq.current++;setPage(p=>p-1)}}><ChevronLeft size={15}/> Previous</button><small>Page {page+1} of {Math.max(1,Math.ceil((result?.count??0)/50))}</small><button disabled={busy||loading||(page+1)*50>=(result?.count??0)} onClick={()=>{seq.current++;setPage(p=>p+1)}}>Next <ChevronRight size={15}/></button></div>
  </div>
  <div className="rp-panel">
   <header><h2><Tag size={18}/> Print queue</h2><span className="rp-count">{queue.length} selected · {total}/{MAX_LABELS} labels</span></header>
   {queue.length?<div className="rp-table"><table><thead><tr><th>Product</th><th>Barcode</th><th>Copies</th><th></th></tr></thead><tbody>{queue.map(line=><tr key={queueKey(line)}><td><strong>{line.name}</strong><small className="bl-line-unit">{line.unit}</small></td><td><code>{line.code}</code></td><td><input className="bl-qty" type="number" aria-label={'Copies for '+line.code} min={1} max={MAX_LABELS} step={1} disabled={busy} value={line.quantity||''} onChange={e=>updateQueue(queue.map(l=>queueKey(l)===queueKey(line)?{...l,quantity:Number(e.target.value)}:l))}/></td><td><button aria-label={'Remove '+line.name} disabled={busy} onClick={()=>updateQueue(queue.filter(l=>queueKey(l)!==queueKey(line)))}><Trash2 size={16}/></button></td></tr>)}</tbody></table></div>:<p>Add one or more product barcodes from the catalogue to prepare labels.</p>}
   <div className="bl-print-options"><label>Label size<select value={size} disabled={busy} onChange={e=>{setSize(e.target.value);setBatch(null)}}><option value="50x30">50 × 30 mm</option><option value="60x40">60 × 40 mm</option><option value="80x50">80 × 50 mm</option></select></label><label><input type="checkbox" checked={price} disabled={busy} onChange={e=>{setPrice(e.target.checked);setBatch(null)}}/> Include current selling price</label><button disabled={busy||!queue.length} onClick={()=>updateQueue([])}>Clear queue</button><button className="rp-primary" disabled={busy||!validQueue(queue)} onClick={()=>void preview()}><Tag size={16}/> Preview labels</button></div>
  </div>
  {batch&&<div className="rp-panel" ref={previewPanel}><header><div><h2><Printer size={18}/> Label preview</h2><p>{batch.width_mm} × {batch.height_mm} mm · {batch.total} labels · Code 128</p></div><button className="rp-primary" disabled={busy} onClick={()=>{try{printLabelBatch(batch)}catch(e){setError(errorMessage(e))}}}><Printer size={17}/> Print {batch.total} {batch.total===1?'label':'labels'}</button></header><div className="bl-preview">{batch.labels.map(label=><LabelCard key={queueKey(label)} label={label} batch={batch}/>)}</div><small>Set your printer to the selected label size, actual size (100%), no margins and no headers or footers. Print one and test with your scanner before running a batch.</small></div>}
 </section>
}
