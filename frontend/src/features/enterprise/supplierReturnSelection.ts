// The accepted receipt line, not the optional LPO header, determines return origin.
type ReceiptLine = { [key: string]: unknown }
const text = (v:unknown) => v == null ? '' : String(v)
export function acceptedStoreLines(lines:ReceiptLine[],receiptId:string,storeId?:string){
  return lines.filter(l=>text(l.goods_receipt)===receiptId && Boolean(receiptId) &&
    l.inventory_changes_applied===true && Number(l.accepted_quantity)>0 &&
    Boolean(text(l.store)) && (!storeId || text(l.store)===storeId))
}
export function returnSourceStores(lines:ReceiptLine[],receiptId:string,stores:ReceiptLine[]){
  const ids=new Set(acceptedStoreLines(lines,receiptId).map(l=>text(l.store)))
  return stores.filter(s=>ids.has(text(s.id)) && s.is_active!==false)
}
export function returnArticles(lines:ReceiptLine[],receiptId:string,storeId:string,items:ReceiptLine[]){
  if(!storeId)return []
  const names=new Map(items.map(i=>[text(i.id),text(i.name)]))
  return [...new Map(acceptedStoreLines(lines,receiptId,storeId).map(l=>[
    text(l.item),{id:text(l.item),name:text(l.item_name)||names.get(text(l.item))||text(l.item_sku)||text(l.item)}
  ])).values()].filter(a=>a.id)
}
