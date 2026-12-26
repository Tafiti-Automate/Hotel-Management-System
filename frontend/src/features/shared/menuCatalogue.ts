import type { Row } from '../../lib/data'

export const menuText=(v:unknown)=>String(v??'')
export const menuPrice=(v:unknown)=>{
 const raw=menuText(v).trim()
 if(!raw||!Number.isFinite(Number(raw)))return '—'
 return new Intl.NumberFormat('en-UG',{minimumFractionDigits:0,maximumFractionDigits:2}).format(Number(raw))
}
export const menuCategory=(row:Row)=>menuText(row.category).trim()||'Uncategorized'
export const menuSubcategory=(row:Row)=>menuText(row.subcategory).trim()||'No subcategory'
export function filterMenu(rows:Row[],category:string,status:string,subcategory=''){
 return rows.filter(row=>(!category||menuCategory(row)===category)&&(!subcategory||menuSubcategory(row)===subcategory)&&(!status||
  (status==='hidden'?row.hidden===true:status==='available'?row.status==='published'&&row.hidden!==true&&Number(row.selling_price)>0:row.status===status)))
}
export function menuSummary(rows:Row[]){
 return {total:rows.length,available:filterMenu(rows,'','available').length,draft:filterMenu(rows,'','draft').length,hidden:filterMenu(rows,'','hidden').length}
}
export const menuFields=['category','description','hidden','selling_price','subcategory','photo_revision'] as const
export function menuChanges(previous:unknown,current:unknown){
 const before=(previous&&typeof previous==='object'?previous:{}) as Row
 const after=(current&&typeof current==='object'?current:{}) as Row
 return menuFields.filter(key=>before[key]!==after[key]).map(key=>({key,before:before[key],after:after[key]}))
}

export function menuGroups(rows:Row[],by:'category'|'subcategory'){
 const groups=new Map<string,{category:string;subcategory:string;items:Row[]}>()
 for(const row of rows){
  const category=menuCategory(row),subcategory=by==='subcategory'?menuSubcategory(row):''
  const key=JSON.stringify([category,subcategory])
  if(!groups.has(key))groups.set(key,{category,subcategory,items:[]})
  groups.get(key)!.items.push(row)
 }
 return Array.from(groups.values()).sort((a,b)=>a.category.localeCompare(b.category)||a.subcategory.localeCompare(b.subcategory))
}
