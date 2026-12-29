import {useRef,useState,useEffect} from 'react'
import {Download, FileUp} from 'lucide-react'
import {useRetailActionDialog} from '../components/RetailActionDialog'
import {captureSessionGuard,createBackendRecord,errorMessage} from '../lib/api'
const headers='sku,name,category_code,base_unit,selling_unit,barcodes,weighted,batch_tracking,expiry_tracking,retail_price,wholesale_price,wholesale_minimum,tax_category,tax_rate,effective_date,evidence'
type Result={total:number;valid:number;new_articles:number;created:number;error_count:number;errors:{row:number;error:string}[];preview_digest:string}
type Catalogue={csv_text:string}|{xlsx_base64:string}
function readWorkbook(file:File):Promise<string>{
 return new Promise((resolve,reject)=>{
  const reader=new FileReader()
  reader.onerror=()=>reject(new Error('Could not read workbook.'))
  reader.onload=()=>{const data=String(reader.result),comma=data.indexOf(',');if(comma<0)reject(new Error('Could not encode workbook.'));else resolve(data.slice(comma+1))}
  reader.readAsDataURL(file)
 })
}
export default function RetailImportPanel({store,onComplete,onBusyChange}:{store:string;onComplete:()=>void;onBusyChange?:(busy:boolean)=>void}){
 const [file,setFile]=useState<Catalogue|null>(null),[name,setName]=useState(''),[result,setResult]=useState<Result|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('')
 const {ask,dialog}=useRetailActionDialog()
 const lock=useRef(false),fileSeq=useRef(0),input=useRef<HTMLInputElement>(null)
 useEffect(()=>{setResult(null);setFile(null);setName('');setError('');fileSeq.current++;if(input.current)input.current.value=''},[store])
 const template=()=>{const blob=new Blob([headers+'\n'],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='axis-retail-import.csv';a.click();URL.revokeObjectURL(url)}
 const run=async(apply:boolean)=>{
  if(lock.current||!file||!store||(apply&&(!result||result.error_count)))return
  lock.current=true;setBusy(true);onBusyChange?.(true);setError('');const valid=captureSessionGuard(),revision=fileSeq.current
  try{
   if(apply&&!await ask({title:'Confirm create-only import',message:'Create the validated new outlet offers. Existing offers and stock will not be overwritten.',confirmLabel:'Create offers',tone:'warning',summary:[{label:'Validated offers',value:String(result?.valid??0)}]}))return
   if(!valid()||revision!==fileSeq.current)return
   const data=await createBackendRecord('retail-catalogue/import',{store,...file,...(apply?{preview_digest:result?.preview_digest}:{})}) as Result
   if(valid()&&revision===fileSeq.current){setResult(data);if(apply){setFile(null);setName('');if(input.current)input.current.value='';onComplete()}}
  }catch(e){if(valid()&&revision===fileSeq.current){setError(errorMessage(e));setResult(null)}}finally{lock.current=false;if(valid()){setBusy(false);onBusyChange?.(false)}}
 }
 return <section className="rp-panel">{dialog}<h2>Catalogue file and validation</h2><p>CSV or Excel (.xlsx) · 500 rows per batch · existing item groups and units required. Use a single worksheet and format SKU, category code and barcodes as text. New articles must begin with their base selling unit. Stock quantities and costs are not imported.</p><button onClick={template}><Download size={17}/> Get catalogue template</button><label>Catalogue file<input ref={input} type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" disabled={busy} onChange={async e=>{const id=++fileSeq.current,f=e.target.files?.[0];setFile(null);setResult(null);setError('');setName(f?.name||'');if(!f)return;if(f.size>1000000){setError('Catalogue exceeds 1 MB. Split into smaller batches.');return}try{const next=f.name.toLowerCase().endsWith('.xlsx')?{xlsx_base64:await readWorkbook(f)}:f.name.toLowerCase().endsWith('.csv')?{csv_text:await f.text()}:null;if(!next)throw Error('Select a CSV or XLSX catalogue.');if(id===fileSeq.current)setFile(next)}catch(err){if(id===fileSeq.current)setError(errorMessage(err))}}}/></label><p>{name}</p><button className="rp-primary" disabled={busy||!file||!store} onClick={()=>void run(false)}><FileUp size={17}/> Validate and preview</button>{error&&<p role="alert">{error}</p>}{result&&<><p>{result.valid} / {result.total} valid · {result.new_articles} new articles · {result.error_count} errors</p>{result.errors.map(e=><p key={e.row}>Row {e.row}: {e.error}</p>)}{result.created>0?<p role="status">Created {result.created} offers.</p>:<button className="rp-primary" disabled={busy||!file||result.error_count>0||!result.valid} onClick={()=>void run(true)}>Confirm create-only import</button>}</>}</section>
}
