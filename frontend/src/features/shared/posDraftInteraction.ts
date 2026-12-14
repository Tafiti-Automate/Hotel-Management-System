export type PendingDraft={key:string;reference:string;check:string;outlet:string;recipe:string;quantity:string;note:string;price:string;name:string}
type RecordLike=Record<string,unknown>
const text=(v:unknown)=>String(v??'').trim()
export function exactMenuItem<T extends RecordLike>(menu:T[],query:string):T|undefined{
 const q=query.trim().toLocaleLowerCase()
 if(!q)return undefined
 const matches=menu.filter(row=>text(row.name).toLocaleLowerCase()===q)
 return matches.length===1?matches[0]:undefined
}
export function matchesPendingLine(row:RecordLike,draft:PendingDraft){
 return Boolean(text(row.id)&&text(row.pos_check)===draft.check&&text(row.client_reference)===draft.reference&&text(row.recipe)===draft.recipe&&Number(row.quantity)===Number(draft.quantity)&&text(row.order_note)===draft.note&&Number(row.unit_price_snapshot)===Number(draft.price))
}
export function mergeConfirmedLine<T extends RecordLike>(rows:T[],row:T):T[]{
 const id=text(row.id)
 if(!id)return rows
 return rows.some(old=>text(old.id)===id)?rows.map(old=>text(old.id)===id?row:old):[...rows,row]
}
