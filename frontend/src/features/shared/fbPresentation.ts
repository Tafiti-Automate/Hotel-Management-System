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
