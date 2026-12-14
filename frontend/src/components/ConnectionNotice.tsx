import {useEffect,useState} from 'react'
import {useApp} from '../state/AppContext'
import {Icon} from './Icon'
import {requiresSharedSnapshot,workspaceStatus} from '../features/shared/workspaceIsolation'
import {connectionState,useBrowserOnline} from '../features/shared/networkExperience'
export default function ConnectionNotice(){
 const app=useApp(),online=useBrowserOnline()
 const [interruptedAt,setInterruptedAt]=useState<number|null>(null)
 useEffect(()=>{
  if(!online)setInterruptedAt(Date.now())
 },[online])
 const shared=requiresSharedSnapshot(app.route)
 const health=workspaceStatus(app.route,app.apiSnapshotMode,app.apiStatus,app.apiCoreSyncedAt)
 const state=connectionState(online,health,interruptedAt,shared?app.apiSyncedAt:app.apiCoreSyncedAt)
 if(state==='normal')return null
 const incomplete=state==='server'&&Boolean(app.apiCoreSyncedAt)
 const title=state==='offline'?'Connection lost':incomplete?'Operational data incomplete':state==='server'?'Server unavailable':'Connection restored — refresh required'
 const detail=state==='offline'?'Keep this page open to retain unfinished input. Do not treat displayed balances or pending operations as current.':state==='server'?(incomplete?'This workspace needs complete records. Independently loaded authorized workspaces remain available.':'The server could not confirm the current data. Check any uncertain operation before retrying.'):'Network access returned, but records still require server verification. No pending transaction is replayed automatically.'
 return <section className="axis-connection-notice" data-state={state} aria-label="Connection status">
 <Icon name={state==='offline'?'wifi_off':state==='server'?'cloud_off':'refresh'} size={19}/>
 <div role="status" aria-live="polite"><strong>{title}</strong><span>{detail}</span>{state==='server'&&app.apiMessage&&<small className="axis-connection-detail">{app.apiMessage}</small>}</div>
 {state!=='offline'&&<button className="mc-action" type="button" disabled={app.apiRefreshing||app.formSaving} onClick={()=>void app.refreshData()}>{app.apiRefreshing?'Checking server…':'Refresh confirmed data'}</button>}
 </section>
}
