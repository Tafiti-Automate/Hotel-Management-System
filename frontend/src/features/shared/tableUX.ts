/** Selection uses stable record identifiers only. Never derive a transaction's
 * selection from an array index after sorting, search or refresh. */
export function selectedRecords<T extends {id?:string}>(rows:readonly T[],selection:Readonly<Record<string,boolean>>):T[]{
 return rows.filter(row=>Boolean(row.id)&&selection[String(row.id)]===true)
}
export function pageRange(total:number,pageIndex:number,pageSize:number){
 const safeTotal=Math.max(0,total)
 if(!safeTotal)return {first:0,last:0}
 const offset=Math.max(0,Math.min(pageIndex,Math.ceil(safeTotal/pageSize)-1))*pageSize
 return {first:offset+1,last:Math.min(safeTotal,offset+pageSize)}
}
