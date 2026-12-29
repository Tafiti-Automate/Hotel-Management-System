import type { Row } from '../../lib/data'
export type TableServiceState='available'|'occupied'|'bill_requested'|'to_clear'|'unknown'
export function tableServiceState(table:Row):TableServiceState {
 const state=String(table.service_state??'')
 if(['available','occupied','bill_requested','to_clear'].includes(state))return state as TableServiceState
 return 'unknown'
}
export const tableServiceLabel:Record<TableServiceState,string>={available:'Available',occupied:'Open order',bill_requested:'Bill requested',to_clear:'Settled · clear table',unknown:'Status unavailable'}
export function tableServiceCounts(tables:Row[]){
 const result:Record<TableServiceState,number>={available:0,occupied:0,bill_requested:0,to_clear:0,unknown:0}
 for(const table of tables)result[tableServiceState(table)]++
 return result
}
export function openTableCheck(table:Row):string{
 const check=table.open_check
 return check&&typeof check==='object'?String((check as Row).id??''):''
}
export function tableChairs(seats:unknown):number{
 const n=Number(seats)
 return Number.isSafeInteger(n)&&n>0?Math.min(n,8):0
}

const text=(value:unknown)=>String(value??'').trim().toLowerCase()
export type ServiceCheckView='open'|'requested'|'history'|'all'
export function filterServiceTables(tables:Row[],filter:TableServiceState|'',search:string):Row[]{
 const query=text(search)
 return tables.filter(table=>(!filter||tableServiceState(table)===filter)&&(!query||[table.code,table.name].some(value=>text(value).includes(query))))
}
export function filterServiceChecks(checks:Row[],view:ServiceCheckView,search:string):Row[]{
 const query=text(search)
 return checks.filter(check=>{
  const open=check.status==='open'
  const matches=view==='all'||(view==='open'&&open)||(view==='requested'&&open&&Boolean(check.bill_requested_at))||(view==='history'&&!open)
  return matches&&(!query||[check.reference,check.table_reference].some(value=>text(value).includes(query)))
 })
}
export function orderProgress(lines:Row[],tickets:Row[]){
 const counts={total:0,draft:0,queued:0,ready:0,unknown:0}
 for(const line of lines){
  if(line.voided_at)continue
  counts.total++
  if(!line.kitchen_ticket){counts.draft++;continue}
  const ticket=tickets.find(row=>text(row.id)===text(line.kitchen_ticket))
  if(ticket?.status==='ready')counts.ready++
  else if(ticket&&['new','seen','processing'].includes(String(ticket.status)))counts.queued++
  else counts.unknown++
 }
 return counts
}
export function ticketAgeLabel(created:unknown,now:number):string {
 const at=Date.parse(String(created??''))
 if(!Number.isFinite(at)||!Number.isFinite(now)||at>now)return 'Time unavailable'
 const minutes=Math.floor((now-at)/60000)
 return minutes<1?'Just received':minutes<60?minutes+' min elapsed':Math.floor(minutes/60)+'h '+minutes%60+'m elapsed'
}
