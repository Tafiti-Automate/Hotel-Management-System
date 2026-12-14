type Identity={id:string;role:string;branchId:string;departmentId:string;isSuperuser:boolean;permissions:string[]}
export function workspaceScope(generation:number,user:Identity,branch:string,route:string){
 return JSON.stringify([generation,user.id,user.role,user.branchId,user.departmentId,user.isSuperuser,[...user.permissions].sort(),branch,route])
}
export type RegisterView={sortKey:string;sortDirection:'asc'|'desc';statusFilter:string;dateFrom:string;dateTo:string;page:number;hiddenColumns:string[];supplierFilter:string;articleFilter:string;categoryFilter:string;filterKey:string}
type ScrollView={document:number;workspace:number}
const views=new Map<string,RegisterView>()
const scrolls=new Map<string,ScrollView>()
function bounded<T>(map:Map<string,T>,key:string,value:T){map.delete(key);map.set(key,value);if(map.size>80){const oldest=map.keys().next().value;if(oldest!==undefined)map.delete(oldest)}}
export const readRegisterView=(key:string)=>views.get(key)
export const writeRegisterView=(key:string,value:RegisterView)=>bounded(views,key,value)
export const readWorkspaceScroll=(key:string)=>scrolls.get(key)
export const writeWorkspaceScroll=(key:string,value:ScrollView)=>bounded(scrolls,key,value)
export function clearRegisterViews(){views.clear();scrolls.clear()}
