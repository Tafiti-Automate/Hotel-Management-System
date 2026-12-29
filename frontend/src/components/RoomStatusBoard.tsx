import {useEffect,useMemo,useState,type ReactNode} from 'react'
import {Icon} from './Icon'
import RecordDetailDrawer from './RecordDetailDrawer'
import type {Row} from '../lib/data'
import {roomState,roomStateLabel,roomTypeLabel,guestLabel,type RoomState} from '../features/shared/frontOfficeExperience'
const text=(value:unknown)=>String(value??'').trim()
const states:RoomState[]=['ready','vacant','occupied','out_of_order','inactive','unknown']
export default function RoomStatusBoard({rooms,ready,refreshing,failed,types=[],reservations=[],guests=[],actions,readyFocus=0}:{rooms:Row[];ready:boolean;refreshing:boolean;failed:boolean;types?:Row[];reservations?:Row[];guests?:Row[];actions?:(room:Row)=>ReactNode;readyFocus?:number}){
 const [floor,setFloor]=useState(''),[state,setState]=useState<RoomState[]>([]),[query,setQuery]=useState(''),[selected,setSelected]=useState('')
 useEffect(()=>{if(readyFocus){setState(['ready']);setFloor('');setQuery('')}},[readyFocus])
 const floors=useMemo(()=>Array.from(new Set(rooms.map(row=>text(row.floor)||'Unspecified'))).sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})),[rooms])
 const visible=useMemo(()=>rooms.filter(row=>(!floor||(text(row.floor)||'Unspecified')===floor)&&(!state.length||state.includes(roomState(row)))&&text(row.number).toLowerCase().includes(query.trim().toLowerCase())).sort((a,b)=>text(a.number).localeCompare(text(b.number),undefined,{numeric:true})),[rooms,floor,state,query])
 const currentGuest=(room:Row)=>roomState(room)==='occupied'?guestLabel(guests.find(g=>text(g.id)===text(reservations.find(r=>r.status==='checked_in'&&text(r.room)===text(room.id))?.customer))):''
 const selectedRoom=ready?rooms.find(row=>text(row.id)===selected):undefined
 return <section className="hs-panel axis-room-board" aria-label="Current room status">
  <div className="hs-panel-head"><h2>Room status board</h2><span role="status">{failed?'Room status unavailable':refreshing?'Refreshing room status':ready?'Last retrieved room status':'Loading room status'}</span></div>
  {ready?<div className="hs-panel-body">
    <div className="axis-room-legend">{states.map(key=><button key={key} type="button" className="axis-room-filter" aria-pressed={state.includes(key)} onClick={()=>setState(prev=>prev.includes(key)?prev.filter(x=>x!==key):[...prev,key])}><i data-room-state={key}/><span>{roomStateLabel[key]}</span><strong>{rooms.filter(row=>roomState(row)===key).length}</strong></button>)}</div>
    <div className="axis-reception-filters"><label>Room number<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Find room"/></label><label>Floor<select value={floor} onChange={e=>setFloor(e.target.value)}><option value="">All floors</option>{floors.map(value=><option key={value}>{value}</option>)}</select></label><button className="hs-button" type="button" onClick={()=>{setQuery('');setFloor('');setState([])}}>Clear filters</button></div>
    <div className="axis-room-grid">{visible.map(room=><button key={text(room.id)} type="button" className="axis-room-tile" data-room-state={roomState(room)} aria-label={'Room '+text(room.number)+', '+roomStateLabel[roomState(room)]} onClick={()=>setSelected(text(room.id))}><div><Icon name="hotel" size={19}/><strong>{text(room.number)}</strong></div><small>{roomTypeLabel(room,types)}</small><span className="axis-fo-room-status">{roomState(room)==='ready'?'Ready · '+text(room.housekeeping_status):roomState(room)==='vacant'?'Vacant · '+(text(room.housekeeping_status)||'review'):roomStateLabel[roomState(room)]}</span>{currentGuest(room)&&<small>{currentGuest(room)}</small>}</button>)}</div>
    {!visible.length&&<div className="hs-empty">No rooms match these filters.</div>}
    <p className="axis-room-note">Current occupancy and housekeeping only. Check availability for arrival and departure dates before assigning a room.</p>
  </div>:failed?<div className="hs-empty">Room status could not be retrieved. Refresh the workspace.</div>:<div className="hs-panel-body axis-document-skeleton" role="status" aria-label="Loading room status">{Array.from({length:6},(_,i)=><span key={i}/>)}</div>}
  {selectedRoom&&<RecordDetailDrawer title="Room details" subtitle={'Room '+text(selectedRoom.number)} record={{number:selectedRoom.number,room_type:roomTypeLabel(selectedRoom,types),floor:selectedRoom.floor||'Unspecified',...(currentGuest(selectedRoom)?{guest:currentGuest(selectedRoom)}:{}),occupancy:selectedRoom.status,housekeeping:selectedRoom.housekeeping_status,operational_state:roomStateLabel[roomState(selectedRoom)]}} actions={!refreshing&&!failed&&actions?<div onClick={()=>setSelected('')}>{actions(selectedRoom)}</div>:undefined} onClose={()=>setSelected('')}/>}
 </section>
}
