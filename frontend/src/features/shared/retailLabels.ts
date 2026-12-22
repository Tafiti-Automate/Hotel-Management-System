export type LabelLine = {offer:string;code:string;quantity:number}
export type Label = LabelLine & {name:string;sku:string;unit:string;price:string|null;modules:number;bars:{x:number;width:number}[];width_mm:number}
export type LabelBatch = {store:string;width_mm:number;height_mm:number;total:number;labels:Label[]}
export const MAX_LABELS=200
export const queueKey=(line:LabelLine)=>JSON.stringify([line.offer,line.code])
export const quantityTotal=(lines:LabelLine[])=>lines.reduce((n,line)=>n+line.quantity,0)
export const validQueue=(lines:LabelLine[])=>lines.length>0&&lines.every(line=>Number.isInteger(line.quantity)&&line.quantity>0)&&quantityTotal(lines)<=MAX_LABELS
export const priceText=(price:string|null)=>price===null?'':'UGX '+Number(price).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
export const barHeight=(height:number)=>height>=40?17:10

// Same physical dimensions and server-encoded symbol in preview and print.
export function labelElement(doc:Document,batch:LabelBatch,label:Label) {
 const section=doc.createElement('section');section.className='label'
 const text=(cls:string,value:string)=>{const node=doc.createElement('div');node.className=cls;node.textContent=value;section.append(node)}
 text('outlet',batch.store)
 text('product',label.name)
 text('unit',label.unit+(label.price===null?'':' · '+priceText(label.price)))
 const svg=doc.createElementNS('http://www.w3.org/2000/svg','svg')
 svg.setAttribute('viewBox','0 0 '+label.modules+' 1')
 svg.setAttribute('preserveAspectRatio','none')
 svg.setAttribute('shape-rendering','crispEdges')
 svg.setAttribute('width',label.width_mm+'mm')
 svg.setAttribute('height',barHeight(batch.height_mm)+'mm')
 for(const bar of label.bars){
  const rect=doc.createElementNS(svg.namespaceURI!,'rect')
  rect.setAttribute('x',String(bar.x));rect.setAttribute('y','0');rect.setAttribute('width',String(bar.width));rect.setAttribute('height','1');rect.setAttribute('fill','black');svg.append(rect)
 }
 section.append(svg);text('code',label.code)
 return section
}
export function printLabelBatch(batch:LabelBatch){
 // Do not render unbounded preview data or unrecognised physical sizes.
 if(!['50x30','60x40','80x50'].includes(batch.width_mm+'x'+batch.height_mm)||!validQueue(batch.labels)||batch.total!==quantityTotal(batch.labels))throw new Error('Invalid label preview. Preview again.')
 const popup=window.open('','_blank','width=680,height=720')
 if(!popup)throw new Error('The print window was blocked. Allow pop-ups for this site and try printing again.')
 try{
  popup.opener=null
  const doc=popup.document
  doc.title='Barcode labels · '+batch.store
  const style=doc.createElement('style')
  style.textContent=`@page{size:${batch.width_mm}mm ${batch.height_mm}mm;margin:0}
  *{box-sizing:border-box}html,body{margin:0;padding:0;background:#fff;color:#000}
  .label{width:${batch.width_mm}mm;height:${batch.height_mm}mm;padding:1.5mm 2mm;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:.5mm;overflow:hidden;break-inside:avoid;break-after:page;font:9px Arial,sans-serif;line-height:1.12;text-align:center}
  .label:last-child{break-after:auto}.outlet{font-size:8px;font-weight:600;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.product{font-size:11px;font-weight:700;max-width:100%;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere}
  .unit{max-width:100%;font-size:9px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.code{font:8px monospace;max-width:100%;overflow-wrap:anywhere}.label svg{display:block;flex:none;max-width:none}
  @media screen{body{background:#eee;padding:12px;display:grid;justify-content:center;gap:8px}.label{background:white;box-shadow:0 1px 6px #999}}
  @media print{body{display:block}.label{margin:0}}
  `
  doc.head.append(style)
  for(const label of batch.labels)for(let i=0;i<label.quantity;i++)doc.body.append(labelElement(doc,batch,label))
  popup.focus();popup.print()
 }catch(error){popup.close();throw error}
}
