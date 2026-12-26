import type { Row } from '../lib/data'
import { tableServiceState,tableServiceLabel,tableChairs } from '../features/shared/fbPresentation'
export default function RestaurantTableCard({table,selected,disabled,onSelect,onClear,configuration=false}:{table:Row;selected?:boolean;disabled?:boolean;onSelect?:()=>void;onClear?:()=>void;configuration?:boolean}){
 const text=(x:unknown)=>String(x??'')
 const state=configuration?'available':tableServiceState(table)
 const chairs=tableChairs(table.seats)
 const occupancy=table.open_check as Row|null|undefined
 const code=text(table.code),name=text(table.name)||code
 const label=configuration?(table.is_active===false?'Inactive':'Configured'):tableServiceLabel[state]
 return <article className={'axis-table-card axis-table-'+state+(selected?' is-selected':'')}>
  <button type="button" className="axis-table-tile" disabled={disabled} aria-pressed={Boolean(selected)} aria-label={name+' · '+label+' · '+text(table.seats)+' seats'} onClick={onSelect}>
    <span className={'axis-table-furniture axis-table-seats-'+chairs} aria-hidden="true">{Array.from({length:chairs},(_,index)=><i key={index} className={'axis-table-chair axis-chair-'+index}/>)}<span className="axis-table-top">{code}</span></span>
    <strong>{name}</strong><span className="axis-table-status"><i aria-hidden="true"/>{label}</span><small>{text(table.seats)} seats{occupancy?.pax?' · '+text(occupancy.pax)+' guests':''}</small>
    {occupancy?.reference&&<small>{text(occupancy.reference)}</small>}
  </button>
  {onClear&&<button type="button" className="hs-button axis-table-clear" disabled={disabled} onClick={onClear}>Confirm table cleared</button>}
 </article>
}
