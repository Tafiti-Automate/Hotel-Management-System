import {useRef,useState} from 'react'
import {captureSessionGuard,createBackendRecord,errorMessage} from '../lib/api'
const headers='sku,name,category_code,base_unit,selling_unit,barcodes,weighted,batch_tracking,expiry_tracking,retail_price,wholesale_price,wholesale_minimum,tax_category,tax_rate,effective_date,evidence'
type Result={total:number;valid:number;new_articles:number;created:number;error_count:number;errors:{row:number;error:string}[];preview_digest:string}
export default function RetailImportPanel({store,onComplete}:{store:string;onComplete:()=>void}){
 const [csv,setCsv]=useState(''),[name,setName]=useState(''),[result,setResult]=useState<Result|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('')
 const lock=useRef(false),fileSeq=useRef(0)
 const template=()=>{const blob=new Blob([headers+'\n'],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='axis-retail-import.csv';a.click();URL.revokeObjectURL(url)}
 const run=async(apply:boolean)=>{
  if(lock.current||!csv||!store||(apply&&(!result||result.error_count)))return
  if(apply&&!window.confirm('Create '+result?.valid+' new outlet offers? Existing offers and stock will not be overwritten.'))return
  lock.current=true;setBusy(true);setError('');const valid=captureSessionGuard()
  try{const data=await createBackendRecord('retail-catalogue/import',{store,csv_text:csv,...(apply?{preview_digest:result?.preview_digest}:{})}) as Result
   if(valid()){setResult(data);if(apply){setCsv('');onComplete()}}
  }catch(e){if(valid()){setError(errorMessage(e));setResult(null)}}finally{lock.current=false;if(valid())setBusy(false)}
 }
 return <section className="rp-panel"><h2>Bulk product import</h2><p>Excel-compatible CSV · 500 rows per batch · existing item groups and units required. New articles must begin with their base selling unit. Stock quantities and costs are not imported.</p><button onClick={template}>Get CSV template</button><label>Catalogue CSV<input type="file" accept=".csv,text/csv" disabled={busy} onChange={async e=>{const id=++fileSeq.current,f=e.target.files?.[0];setCsv('');setResult(null);setError('');setName(f?.name||'');if(!f)return;if(f.size>1000000){setError('CSV exceeds 1 MB. Split into smaller batches.');return}try{const text=await f.text();if(id===fileSeq.current)setCsv(text)}catch(err){if(id===fileSeq.current)setError(errorMessage(err))}}}/></label><p>{name}</p><button disabled={busy||!csv} onClick={()=>void run(false)}>Validate and preview</button>{error&&<p role="alert">{error}</p>}{result&&<><p>{result.valid} / {result.total} valid · {result.new_articles} new articles · {result.error_count} errors</p>{result.errors.map(e=><p key={e.row}>Row {e.row}: {e.error}</p>)}{result.created>0?<p role="status">Created {result.created} offers.</p>:<button className="rp-primary" disabled={busy||!csv||result.error_count>0||!result.valid} onClick={()=>void run(true)}>Confirm create-only import</button>}</>}</section>
}
