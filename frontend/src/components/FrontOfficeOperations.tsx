import type {Row} from '../lib/data'
import {reservationViews,reservationsForView,roomCounts,type ReservationView} from '../features/shared/frontOfficeExperience'
export function OperationMetrics({rooms,reservations,date,roomReady,reservationReady,onView,onRooms}:{rooms:Row[];reservations:Row[];date:string;roomReady:boolean;reservationReady:boolean;onView:(view:ReservationView)=>void;onRooms:()=>void}){
 const count=roomCounts(rooms),arrivals=reservationsForView(reservations,'arrivals',date),departures=reservationsForView(reservations,'departures',date),inhouse=reservationsForView(reservations,'inhouse',date)
 const overdue=departures.filter(r=>String(r.departure_date)<date).length
 const occupiedRooms=new Set(inhouse.map(r=>r.room).filter(Boolean)).size
 const countLabel=(n:number,singular:string,plural:string)=>n+' '+(n===1?singular:plural)
 const pax=inhouse.reduce((n,r)=>n+(Number(r.adults)||0)+(Number(r.children)||0),0)
 const cards=[{title:'Arrivals today',value:arrivals.length,detail:arrivals.filter(r=>r.status==='reserved').length+' pending · '+arrivals.filter(r=>r.status==='checked_in').length+' checked in',action:()=>onView('arrivals'),ready:reservationReady},{title:'Departures due',value:departures.length,detail:overdue+' overdue',action:()=>onView('departures'),ready:reservationReady,alert:overdue>0},{title:'In-house guests',value:pax,detail:countLabel(occupiedRooms,'room','rooms')+' · '+countLabel(inhouse.length,'stay','stays'),action:()=>onView('inhouse'),ready:reservationReady},{title:'Rooms ready now',value:count.ready,detail:count.dirty+' vacant '+(count.dirty===1?'needs':'need')+' review',action:onRooms,ready:roomReady},{title:'Current occupancy',value:count.sellable?Math.round(100*count.occupied/count.sellable)+'%':'—',detail:count.occupied+' occupied / '+count.sellable+' operational rooms',action:()=>onView('inhouse'),ready:roomReady}]
 return <div className="hs-stats axis-fo-metrics">{cards.map(c=><button type="button" key={c.title} className="hs-metric axis-fo-metric" data-alert={!!c.alert&&c.ready} disabled={!c.ready} onClick={c.action}><span>{c.title}</span><strong>{c.ready?c.value:'—'}</strong><small>{c.ready?c.detail:'Awaiting verified records'}</small></button>)}</div>
}
export function ReservationTabs({rows,date,view,onChange,ready}:{rows:Row[];date:string;view:ReservationView;onChange:(view:ReservationView)=>void;ready:boolean}){
 return <div role="group" aria-label="Reservation workflow" className="axis-fo-tabs">{reservationViews.map(([key,label])=><button type="button" className={'hs-button '+(view===key?'hs-button-primary':'')} key={key} aria-pressed={view===key} onClick={()=>onChange(key)}>{label}<span>{ready?reservationsForView(rows,key,date).length:'—'}</span></button>)}</div>
}
