/** Presentation-only menu helpers: only route-authorized entries survive. */
export interface NavItem { route: string; label: string; icon?: string }
export interface NavGroup { heading: string; items: NavItem[] }

export function prepareRoleNavigation(groups: readonly NavGroup[], home: string, allowed: (route:string)=>boolean): NavGroup[] {
 const seen=new Set<string>()
 const permitted=groups.map(group=>({...group,items:group.items.filter(item=>{
  if(seen.has(item.route)||!allowed(item.route))return false
  seen.add(item.route);return true
 })})).filter(group=>group.items.length)
 const primary=permitted.flatMap(group=>group.items).find(item=>item.route===home)
 if(!primary)return permitted
 return [{heading:'Start here',items:[primary]},...permitted.map(group=>({...group,items:group.items.filter(item=>item.route!==home)})).filter(group=>group.items.length)]
}
export function searchRoleNavigation(groups:readonly NavGroup[], input:string):NavGroup[]{
 const terms=input.toLowerCase().trim().split(/\s+/).filter(Boolean)
 if(!terms.length)return [...groups]
 return groups.map(group=>({...group,items:group.items.filter(item=>{
  const searchable=(group.heading+' '+item.label+' '+item.route.replace(/[-_]/g,' ')).toLowerCase()
  return terms.every(term=>searchable.includes(term))
 })})).filter(group=>group.items.length)
}
