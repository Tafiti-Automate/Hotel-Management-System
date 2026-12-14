import {useMemo,useState} from 'react'
import {Icon} from './Icon'
import RecordDetailDrawer from './RecordDetailDrawer'
import type {Row} from '../lib/data'
import {roomState,roomStateLabel,type RoomState} from '../features/shared/frontOfficeExperience'
const text=(value:unknown)=>String(value??'').trim()
const states:RoomState[]=['ready','vacant','occupied','out_of_order','inactive','unknown']
export default function RoomStatusBoard({rooms,ready,refreshing,failed}:{rooms:Row[];ready:boolean;refreshing:boolean;failed:boolean}){
 const [floor,setFloor]=useState(''),[state,setState]=useState<RoomState|''>(''),[query,setQuery]=useState(''),[selected,setSelected]=useState('')
 const floors=useMemo(()=>Array.from(new Set(rooms.map(row=>text(row.floor)||'Unspecified'))).sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})),[rooms])
 const visible=useMemo(()=>rooms.filter(row=>(!floor||(text(row.floor)||'Unspecified')===floor)&&(!state||roomState(row)===state)&&text(row.number).toLowerCase().includes(query.trim().toLowerCase())).sort((a,b)=>text(a.number).localeCompare(text(b.number),undefined,{numeric:true})),[rooms,floor,state,query])
 const selectedRoom=ready?rooms.find(row=>text(row.id)===selected):undefined
 return <section className="hs-panel axis-room-board" aria-label="Current room status">
  <div className="hs-panel-head"><h2>Room status board</h2><span role="status">{failed?'Room status unavailable':refreshing?'Refreshing room status':ready?'Last retrieved room status':'Loading room status'}</span></div>
  {ready?<div className="hs-panel-body">
    <div className="axis-room-legend">{states.map(key=><button key={key} type="button" className="axis-room-filter" aria-pressed={state===key} onClick={()=>setState(state===key?'':key)}><i data-room-state={key}/><span>{roomStateLabel[key]}</span><strong>{rooms.filter(row=>roomState(row)===key).length}</strong></button>)}</div>
    <div className="axis-reception-filters"><label>Room number<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Find room"/></label><label>Floor<select value={floor} onChange={e=>setFloor(e.target.value)}><option value="">All floors</option>{floors.map(value=><option key={value}>{value}</option>)}</select></label><button className="hs-button" type="button" onClick={()=>{setQuery('');setFloor('');setState('')}}>Clear filters</button></div>
    <div className="axis-room-grid">{visible.map(room=><button key={text(room.id)} type="button" className="axis-room-tile" data-room-state={roomState(room)} aria-label={'Room '+text(room.number)+', '+roomStateLabel[roomState(room)]} onClick={()=>setSelected(text(room.id))}><div><Icon name="hotel" size={19}/><strong>{text(room.number)}</strong></div><span>{roomStateLabel[roomState(room)]}</span><small>{text(room.floor)||'Floor unspecified'} · {text(room.housekeeping_status)||'Unknown condition'}</small></button>)}</div>
    {!visible.length&&<div className="hs-empty">No rooms match these filters.</div>}
    <p className="axis-room-note">Current occupancy and housekeeping only. Check availability for arrival and departure dates before assigning a room.</p>
  </div>:failed?<div className="hs-empty">Room status could not be retrieved. Refresh the workspace.</div>:<div className="hs-panel-body axis-document-skeleton" role="status" aria-label="Loading room status">{Array.from({length:6},(_,i)=><span key={i}/>)}</div>}
  {selectedRoom&&<RecordDetailDrawer title="Room details" subtitle={'Room '+text(selectedRoom.number)} record={{number:selectedRoom.number,floor:selectedRoom.floor||'Unspecified',occupancy:selectedRoom.status,housekeeping:selectedRoom.housekeeping_status,operational_state:roomStateLabel[roomState(selectedRoom)]}} onClose={()=>setSelected('')}/>}
 </section>
}
