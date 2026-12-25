import type {Row} from '../../lib/data'
import {calendarDateInKampala, daysUntil} from '../../lib/operationalSignals'

export function batchQuery({branchId,query,store,from,to,page,pageSize=25}:{branchId:string;query:string;store:string;from:string;to:string;page:number;pageSize?:number}){
 const params=new URLSearchParams({'store__branch':branchId,ordering:'expiry_date,received_date,id',page:String(page),page_size:String(pageSize)})
 if(query.trim())params.set('search',query.trim())
 if(store)params.set('store',store)
 if(from)params.set('expiry_date__gte',from)
 if(to)params.set('expiry_date__lte',to)
 return params.toString()
}

export type ExpiryShortcut='all'|'expired'|'today'|'upcoming'
function shiftDate(day:string, offset:number){
 const timestamp=Date.parse(day+'T00:00:00Z')
 if(!Number.isFinite(timestamp)||new Date(timestamp).toISOString().slice(0,10)!==day)throw Error('Invalid expiry filter date.')
 return new Date(timestamp+offset*86400000).toISOString().slice(0,10)
}
export function batchExpiryRange(shortcut:ExpiryShortcut,today=calendarDateInKampala()):{from:string;to:string}{
 if(shortcut==='all')return {from:'',to:''}
 if(shortcut==='expired')return {from:'',to:shiftDate(today,-1)}
 if(shortcut==='today')return {from:today,to:today}
 return {from:shiftDate(today,1),to:shiftDate(today,90)}
}
export function batchStatus(row:Row,today=calendarDateInKampala()){
 if(row.is_depleted===true)return 'Depleted'
 if(!row.expiry_date)return 'No expiry recorded'
 const days=daysUntil(row.expiry_date,today)
 if(days===null)return 'Expiry unavailable'
 if(days<0)return 'Expired'
 if(days===0)return 'Expires today'
 return days<=90?'Expiring':'Fresh'
}
export function batchCsv(rows:Row[]){
 const cell=(v:unknown)=>{let s=String(v??'');if(/^[\s]*[=+\-@]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"'}
 return [['Batch','Article','SKU','Store','Base unit','Original quantity','Remaining quantity','Expiry','Status'],...rows.map(row=>[row.batch_number||row.id,row.item_name||row.item,row.item_sku,row.store_name||row.store,row.base_unit_name,row.quantity,row.remaining_quantity,row.expiry_date,batchStatus(row)])].map(line=>line.map(cell).join(',')).join('\r\n')
}
