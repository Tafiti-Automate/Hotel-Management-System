import {browserProductBrand} from '../../lib/productBrand'
export type PaperWidth=58|80
type ReceiptContext={business_name?:string;legal_name?:string;address?:string;phone?:string;email?:string;tin?:string;branch_name?:string;branch_code?:string;outlet_name?:string;cashier_name?:string;cashier_code?:string}
type ReceiptLine={name:string;unit:string;quantity:string;unit_price:string;gross:string;sku?:string;tax_category?:string;tax_rate?:string}
type TaxBreakdown={category:string;rate:string;net:string;tax:string;gross:string}
export type PrintReceipt={receipt_number:string;business_date:string;recorded_at?:string;till_id?:string;currency?:string;payment_method?:string;receipt_context?:ReceiptContext;identity_source?:'snapshot'|'current';lines:ReceiptLine[];gross:string;net?:string;tax:string;tax_breakdown?:TaxBreakdown[];tendered:string;change:string;notice:string}
export type ReceiptMode='receipt'|'reprint'|'diagnostic'
export const printableWidth=(paper:PaperWidth)=>paper===58?48:72
export function validateScan(raw:string):string{
 const code=raw.trim()
 if(!/^[!-~]{1,100}$/.test(code))throw new Error('Barcode must contain 1–100 printable non-space ASCII characters.')
 return code
}
export function compareScans(expected:string,reads:string[]){
 const wanted=validateScan(expected)
 return {count:reads.length,matched:reads.filter(v=>v===wanted).length,mismatched:reads.filter(v=>v!==wanted).length}
}

// Format only recorded amounts. Never calculate VAT using current tax rules.
export const receiptMoney=(v:string|undefined)=>v==null||v.trim()===''||!Number.isFinite(Number(v))?'—':Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
export const receiptQuantity=(v:string)=>Number.isFinite(Number(v))?Number(v).toLocaleString('en-UG',{maximumFractionDigits:4}):'—'
export function receiptDateTime(recorded?:string){
 if(!recorded||!/(Z|[+-]\d\d:\d\d)$/.test(recorded))return null
 const d=new Date(recorded)
 if(Number.isNaN(d.getTime()))return null
 const tz='Africa/Kampala'
 return {date:new Intl.DateTimeFormat('en-GB',{timeZone:tz,day:'2-digit',month:'short',year:'numeric'}).format(d),
  time:new Intl.DateTimeFormat('en-GB',{timeZone:tz,hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(d)+' EAT'}
}
export function receiptTaxLabel(category?:string,rate?:string){
 if(category==='standard'&&rate!==undefined&&Number.isFinite(Number(rate))&&Number(rate)>0)return 'VAT '+receiptQuantity(rate)+'%'
 if(category==='zero')return 'Zero-rated'
 if(category==='exempt')return 'Exempt'
 return ''
}
export function receiptItemCount(lines:ReceiptLine[]){
 const quantities=lines.map(l=>Number(l.quantity))
 const count=quantities.every(v=>Number.isSafeInteger(v)&&v>0)?quantities.reduce((a,b)=>a+b,0):null
 return count!==null&&Number.isSafeInteger(count)?receiptQuantity(String(count))+' units · '+lines.length+' product line'+(lines.length===1?'':'s'):lines.length+' product line'+(lines.length===1?'':'s')
}

/** Build the same black-and-white layout for preview and printer. All merchant/product data is text, not HTML. */
export function renderThermalReceipt(doc:Document,r:PrintReceipt,paper:PaperWidth,mode:ReceiptMode,wordmark:string){
 const sample=mode==='diagnostic',width=printableWidth(paper),ctx=r.receipt_context??{},date=receiptDateTime(r.recorded_at)
 doc.title=(sample?'Printer diagnostic ':'Sales receipt ')+r.receipt_number
 const style=doc.createElement('style')
 style.textContent=`
 *{box-sizing:border-box}html{background:#edf0f3}body{margin:0;color:#111;background:transparent;font:11px Arial,Helvetica,sans-serif;font-variant-numeric:tabular-nums;line-height:1.38}
 .receipt{width:${width}mm;max-width:100%;margin:12px auto;background:#fff;padding:3mm;box-shadow:0 2px 12px #0002;overflow-wrap:anywhere}
 h1,h2,p{margin:0}h1{font-size:${paper===58?15:18}px;line-height:1.18;letter-spacing:.2px}h2{font-size:12px;letter-spacing:1px}p{font-size:10px}
 .center{text-align:center}.header{display:grid;gap:3px}.subheading{margin-top:7px}
 .muted{font-size:9px;color:#333}.receipt-id{font-family:monospace;font-size:10px;line-height:1.35;font-weight:bold;overflow-wrap:anywhere}
 .rule{border-top:1px dashed #222;margin:8px 0}.row{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:6px;align-items:baseline;padding:2px 0}
 .row span:last-child{text-align:right;overflow-wrap:anywhere}.meta{font-size:10px}.meta .row{grid-template-columns:36% minmax(0,1fr)}
 .item{padding:5px 0;border-bottom:1px dotted #888;break-inside:avoid}.item:last-child{border-bottom:0}.item-name{font-size:11px;font-weight:700}
 .item-meta{font-size:9px;color:#333}.item .row{grid-template-columns:minmax(0,1fr) minmax(0,1fr);padding-bottom:0}.amount{font-weight:700}
 .section-label{font-size:10px;font-weight:700;letter-spacing:.25px}.summary{font-size:11px}
 .total{border-top:2px solid #111;border-bottom:2px solid #111;margin:5px 0;padding:7px 0;font-size:${paper===58?13:15}px;font-weight:800}
 .tax-grid{width:100%;border-collapse:collapse;table-layout:fixed;font-size:9px;line-height:1.32}.tax-grid th,.tax-grid td{padding:3px 2px;text-align:right;border-bottom:1px dotted #aaa;overflow-wrap:anywhere;vertical-align:top}.tax-grid th:first-child,.tax-grid td:first-child{text-align:left;width:36%}
 .footer{margin-top:10px;display:grid;gap:5px;text-align:center}.fiscal{font-size:9px;line-height:1.35}.warning{font-weight:bold;border:1px solid #111;padding:5px;text-align:center}
 @page{margin:2mm}
 @media print{html,body{background:#fff;max-width:${width}mm;margin:0}.receipt{width:${width}mm;max-width:100%;margin:0;padding:0;box-shadow:none}.footer,.summary,.tax-grid tr{break-inside:avoid}}
 `
 doc.head.append(style)
 const root=doc.createElement('main');root.className='receipt';doc.body.replaceChildren(root)
 const add=(parent:HTMLElement,tag:string,value='',className='')=>{const e=doc.createElement(tag);if(className)e.className=className;e.textContent=value;parent.append(e);return e}
 const rule=()=>add(root,'div','','rule')
 const row=(parent:HTMLElement,label:string,value:string,className='')=>{const e=add(parent,'div','','row '+className);add(e,'span',label);add(e,'span',value);return e}
 const display=(value?:string)=>value?.trim()||''
 const header=add(root,'header','','center header')
 const merchant=display(ctx.business_name)
 add(header,'h1',merchant||wordmark)
 if(display(ctx.legal_name)&&ctx.legal_name!==merchant)add(header,'p',ctx.legal_name)
 const outlet=[ctx.branch_name!==merchant?display(ctx.branch_name):'',display(ctx.outlet_name)].filter(Boolean).filter((v,i,a)=>a.indexOf(v)===i).join(' · ')
 if(outlet)add(header,'p',outlet)
 if(display(ctx.address))add(header,'p',ctx.address)
 if(display(ctx.phone))add(header,'p','Tel: '+ctx.phone)
 if(display(ctx.email))add(header,'p',ctx.email)
 if(display(ctx.tin))add(header,'p','TIN: '+ctx.tin)
 add(header,'h2',sample?'PRINTER DIAGNOSTIC':mode==='reprint'?'SALES RECEIPT · REPRINT':'SALES RECEIPT','subheading')
 if(sample)add(root,'p','SAMPLE ONLY — NOT A SALE','warning')
 rule()
 add(root,'p','Receipt number','muted')
 add(root,'p',r.receipt_number,'receipt-id')
 const meta=add(root,'div','','meta')
 row(meta,'Recorded date',date?.date??r.business_date)
 if(!sample)row(meta,'Recorded time',date?.time??'Not available')
 if(date&&r.business_date)row(meta,'Business date',r.business_date)
 if(ctx.cashier_name)row(meta,'Cashier',ctx.cashier_name)
 if(ctx.cashier_code)row(meta,'Cashier ID',ctx.cashier_code)
 if(r.till_id)row(meta,'Till reference',r.till_id.slice(0,8).toUpperCase())
 if(sample)row(meta,'Paper size',paper+' mm')
 rule()
 row(root,'ITEM / QTY × PRICE','AMOUNT','section-label')
 for(const l of r.lines){
  const block=add(root,'div','','item')
  add(block,'div',l.name,'item-name')
  const details=[display(l.sku),display(l.unit),receiptTaxLabel(l.tax_category,l.tax_rate)].filter(Boolean).join(' · ')
  if(details)add(block,'div',details,'item-meta')
  const amounts=row(block,receiptQuantity(l.quantity)+' × '+receiptMoney(l.unit_price),receiptMoney(l.gross))
  amounts.lastElementChild?.classList.add('amount')
 }
 add(root,'p',receiptItemCount(r.lines),'muted')
 rule()
 const currency=r.currency||'UGX',summary=add(root,'section','','summary')
 if(r.net!==undefined)row(summary,'Subtotal excl. VAT',receiptMoney(r.net))
 row(summary,'VAT included',receiptMoney(r.tax))
 row(summary,'TOTAL '+currency,receiptMoney(r.gross),'total')
 row(summary,'Payment method',r.payment_method||'Cash')
 row(summary,'Cash received',receiptMoney(r.tendered))
 row(summary,'Change due',receiptMoney(r.change),'amount')
 if(r.tax_breakdown?.length){
  rule();add(root,'div','VAT BREAKDOWN ('+currency+')','section-label')
  const table=doc.createElement('table');table.className='tax-grid';root.append(table)
  const head=table.createTHead().insertRow()
  for(const label of ['VAT category','Excl. VAT','VAT'])add(head,'th',label)
  const body=table.createTBody()
  for(const tax of r.tax_breakdown){
   const tr=body.insertRow()
   for(const v of [receiptTaxLabel(tax.category,tax.rate)||'Unclassified',receiptMoney(tax.net),receiptMoney(tax.tax)])add(tr,'td',v)
  }
 }else if(!sample){rule();add(root,'p','Detailed VAT classification unavailable for this receipt.','muted')}
 rule()
 const footer=add(root,'footer','','footer')
 if(!sample){
  add(footer,'strong','Thank you for shopping with us!')
  if(r.identity_source==='current')add(footer,'p','Business and cashier labels reflect current records. Transaction amounts and time are original.','muted')
  add(footer,'p','Internal sales receipt — not an EFRIS fiscal invoice.','fiscal')
  if(merchant&&merchant.toUpperCase()!==wordmark.toUpperCase())add(footer,'p',wordmark,'muted')
 }else add(footer,'p',r.notice,'fiscal')
 return root
}
export function printThermal(r:PrintReceipt,paper:PaperWidth,mode:ReceiptMode='receipt'){
 const win=window.open('','_blank','width=430,height=750')
 if(!win)throw new Error('Allow the receipt print window in your browser.')
 win.opener=null
 renderThermalReceipt(win.document,r,paper,mode,browserProductBrand().wordmark)
 win.focus();win.print()
}
