// Only display preferences are persisted. Never store search terms, records,
// selection, filters or operational data in a view preference.
export type RegisterView={compact:boolean;pinFirst:boolean;hidden:string[]}
export const defaultRegisterView: RegisterView={compact:false,pinFirst:true,hidden:[]}
export function normalizeRegisterView(value:unknown,optionalColumns:readonly string[]):RegisterView{
 if(value===null||value===undefined)return {...defaultRegisterView,hidden:[]}
 const v=value&&typeof value==='object'?value as Partial<RegisterView>:{}
 const allowed=new Set(optionalColumns)
 return {compact:v.compact===true,pinFirst:v.pinFirst===true,
  hidden:Array.isArray(v.hidden)?Array.from(new Set(v.hidden.filter(id=>typeof id==='string'&&allowed.has(id)))):[]}
}
export function registerViewKey(scope:readonly string[],label:string){
 return 'axis:register-view:v1:'+JSON.stringify([...scope,label])
}
