import {CalendarDays, CalendarRange, LayoutGrid, Rows3} from 'lucide-react'
import type {PlanningView} from '../features/shared/frontOfficeCalendar'

export default function FrontDeskPlanningNavigation({view,onChange}:{view:PlanningView;onChange:(view:PlanningView)=>void}){
 const views = [
  {id:'status',label:'Room status',icon:LayoutGrid},
  {id:'calendar',label:'Reservation calendar',icon:CalendarDays},
  {id:'timeline',label:'Stay timeline',icon:CalendarRange},
  {id:'planner',label:'Monthly planner',icon:Rows3},
 ] as const
 return <nav className="axis-fo-room-views axis-planning-nav" aria-label="Room planning view">
  {views.map(({id,label,icon:Symbol})=><button key={id} type="button" className="hs-button" aria-pressed={view===id} onClick={()=>onChange(id)}><Symbol size={16} aria-hidden="true"/>{label}</button>)}
 </nav>
}
