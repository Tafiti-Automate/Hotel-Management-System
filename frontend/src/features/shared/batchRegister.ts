import type {Row} from '../../lib/data'
export function batchQuery({branchId,query,store,from,to,page,pageSize=25}:{branchId:string;query:string;store:string;from:string;to:string;page:number;pageSize?:number}){
 const params=new URLSearchParams({'store__branch':branchId,ordering:'expiry_date,received_date,id',page:String(page),page_size:String(pageSize)})
 if(query.trim())params.set('search',query.trim())
 if(store)params.set('store',store)
 if(from)params.set('expiry_date__gte',from)
 if(to)params.set('expiry_date__lte',to)
 return params.toString()
}
export function batchStatus(row:Row){
 if(row.is_depleted===true)return 'Depleted'
 if(!row.expiry_date)return 'No expiry recorded'
 const expiry=Date.parse(String(row.expiry_date)+'T00:00:00Z')
 if(!Number.isFinite(expiry))return 'Expiry unavailable'
 const today=Date.parse(new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())+'T00:00:00Z')
 if(expiry<today)return 'Expired'
 return expiry-today<=90*86400000?'Expiring':'Fresh'
}
export function batchCsv(rows:Row[]){
 const cell=(v:unknown)=>{let s=String(v??'');if(/^[\s]*[=+\-@]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"'}
 return [['Batch','Article','SKU','Store','Remaining','Expiry','Status'],...rows.map(row=>[row.batch_number||row.id,row.item_name||row.item,row.item_sku,row.store_name||row.store,row.remaining_quantity,row.expiry_date,batchStatus(row)])].map(line=>line.map(cell).join(',')).join('\r\n')
}
