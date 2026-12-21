import {browserProductBrand} from '../../lib/productBrand'
export type PaperWidth=58|80
export type PrintReceipt={receipt_number:string;business_date:string;lines:{name:string;unit:string;quantity:string;unit_price:string;gross:string}[];gross:string;tax:string;tendered:string;change:string;notice:string}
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
const fmt=(v:string)=>Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
export function printThermal(r:PrintReceipt,paper:PaperWidth,sample=false){
 const win=window.open('','_blank','width=420,height=680')
 if(!win)throw new Error('Allow the receipt print window in your browser.')
 win.opener=null
 const doc=win.document;doc.title=(sample?'Printer diagnostic ':'Internal receipt ')+r.receipt_number
 const style=doc.createElement('style')
 style.textContent='*{box-sizing:border-box}body{font:11px monospace;margin:0;width:'+printableWidth(paper)+'mm;color:black;background:white;overflow-wrap:anywhere}h1{font-size:14px}pre{white-space:pre-wrap}hr{border:0;border-top:1px dashed #777}@page{margin:2mm} @media screen{body{margin:8px}}'
 doc.head.append(style)
 const add=(tag:string,text:string)=>{const e=doc.createElement(tag);e.textContent=text;doc.body.append(e)}
 add('h1',browserProductBrand().wordmark.toUpperCase()+' — '+(sample?'PRINTER TEST':'Internal receipt'))
 add('p',r.receipt_number+' · '+r.business_date)
 add('p',sample?'SAMPLE ONLY — NOT A SALE':'REPRINT / INTERNAL — NOT AN EFRIS INVOICE')
 if(sample)add('pre','Paper: '+paper+'mm\n12345678901234567890123456789012')
 r.lines.forEach(l=>add('p',l.name+' / '+l.unit+' × '+l.quantity+' @ '+fmt(l.unit_price)+' = '+fmt(l.gross)))
 doc.body.append(doc.createElement('hr'))
 add('pre','Total UGX '+fmt(r.gross)+'\nTax '+fmt(r.tax)+'\nCash '+fmt(r.tendered)+'\nChange '+fmt(r.change))
 add('p',r.notice);win.focus();win.print()
}
