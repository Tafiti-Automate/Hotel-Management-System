import { useMemo } from 'react'
import { operationalStatus } from '../lib/operationalSignals'

export default function RegisterStatusFilters({statuses,total,active,onChange}:{statuses:readonly string[];total:number;active:string;onChange:(value:string)=>void}){
 const entries=useMemo(()=>{
  const counts=new Map<string,number>()
  for(const value of statuses)if(value)counts.set(value,(counts.get(value)||0)+1)
  return [...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]))
 },[statuses])
 if(entries.length<2)return null
 const visible=entries.slice(0,5)
 if(active&&!visible.some(([status])=>status===active)){
  const selected=entries.find(([status])=>status===active)
  if(selected)visible[visible.length-1]=selected
 }
 return <div className="axis-register-quick-filter" role="group" aria-label="Quick status filters, counts before other filters">
  <button type="button" aria-pressed={!active} onClick={()=>onChange('')}><span>All</span><small>{total.toLocaleString()}</small></button>
  {visible.map(([status,count])=><button key={status} type="button" aria-pressed={active===status} data-tone={operationalStatus(status).tone} onClick={()=>onChange(status)}><span className="axis-filter-dot"/><span>{operationalStatus(status).label}</span><small>{count.toLocaleString()}</small></button>)}
  {entries.length>visible.length&&<span className="axis-register-more-status">More in status filter</span>}
 </div>
}
