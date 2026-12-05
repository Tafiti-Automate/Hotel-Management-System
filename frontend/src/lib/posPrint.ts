export type PrinterProfile = { label:string; paper:'58mm'|'80mm'|'A4' }
export type PrintKind = 'kot'|'bill'|'receipt'
export type DocumentOptions = {footer_note:string;kot_notes:string[];printers?:Partial<Record<PrintKind,PrinterProfile>>}

export function printStyles(paper:unknown):string {
  const width=paper==='58mm'?'50mm':paper==='80mm'?'72mm':'190mm'
  const page=paper==='A4'?'A4':'auto'
  const font=paper==='58mm'||paper==='80mm'?'11px':'13px'
  return `@page{size:${page};margin:3mm} *{box-sizing:border-box} body{width:${width};max-width:100%;margin:0 auto;font:${font}/1.4 Arial,sans-serif;color:#000;background:#fff;overflow-wrap:anywhere} h2{font-size:1.25em;text-align:center;margin:0 0 8px} h3{font-size:1.1em} p{margin:4px 0;white-space:pre-wrap} table{width:100%;border-collapse:collapse;table-layout:fixed} td{padding:3px 1px!important;font-size:0.92em;vertical-align:top} td:first-child{width:40%} tr{break-inside:avoid} @media print{body{margin:0} .print-instructions{display:none}}`
}

export function configurePrint(doc:Document,profile?:PrinterProfile){
  const style=doc.createElement('style')
  style.textContent=printStyles(profile?.paper||'A4')
  doc.head.append(style)
  const note=doc.createElement('p')
  note.className='print-instructions'
  note.textContent='Select '+(profile?.label||'the correct printer')+' and matching paper in your system print dialog. No automatic printer routing.'
  doc.body.append(note)
}
