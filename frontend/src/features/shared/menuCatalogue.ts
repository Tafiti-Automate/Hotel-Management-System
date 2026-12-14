import type { Row } from '../../lib/data'

export const menuText=(v:unknown)=>String(v??'')
export const menuPrice=(v:unknown)=>{
 const raw=menuText(v).trim()
 if(!raw||!Number.isFinite(Number(raw)))return '—'
 return new Intl.NumberFormat('en-UG',{minimumFractionDigits:0,maximumFractionDigits:2}).format(Number(raw))
}
export const menuCategory=(row:Row)=>menuText(row.category).trim()||'Uncategorized'
export function filterMenu(rows:Row[],category:string,status:string){
 return rows.filter(row=>(!category||menuCategory(row)===category)&&(!status||
  (status==='hidden'?row.hidden===true:status==='available'?row.status==='published'&&row.hidden!==true&&Number(row.selling_price)>0:row.status===status)))
}
export function menuSummary(rows:Row[]){
 return {total:rows.length,available:filterMenu(rows,'','available').length,draft:filterMenu(rows,'','draft').length,hidden:filterMenu(rows,'','hidden').length}
}
export const menuFields=['category','description','hidden','selling_price'] as const
export function menuChanges(previous:unknown,current:unknown){
 const before=(previous&&typeof previous==='object'?previous:{}) as Row
 const after=(current&&typeof current==='object'?current:{}) as Row
 return menuFields.filter(key=>before[key]!==after[key]).map(key=>({key,before:before[key],after:after[key]}))
}
