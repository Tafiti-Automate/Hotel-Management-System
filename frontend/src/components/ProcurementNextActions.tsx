import { useEffect, useState } from 'react'
import { Icon } from './Icon'
import { useApp } from '../state/AppContext'
import { canAccessRoute } from '../lib/access'
import { calendarDateInKampala } from '../lib/operationalSignals'
import { captureSessionGuard, getSessionGeneration, readBackendPayload, readBackendRecords } from '../lib/api'
import { workspaceScope } from '../features/shared/registerContinuity'
import { buildRoleTasks, priorityTaskGroup, procurementPlan, type RoleTaskGroup, type TaskData, type TaskRow, type TaskSource } from '../features/shared/procurementRoleTasks'
import './procurement-next-actions.css'

type LoadState={scope:string; status:'loading'|'ready'; data:TaskData}
const prettyDate=(value:string)=>value?new Intl.DateTimeFormat('en-UG',{timeZone:'Africa/Kampala',day:'numeric',month:'short',year:'numeric'}).format(new Date(value)):''
const approvalLabels:Record<string,string>={'procurement manager':'Procurement Manager','financial manager':'Financial Manager','general manager':'General Manager'}

/** Uses the same read-only, role-scoped endpoints as the operational queues. */
async function loadSource(source:TaskSource,role:string,workflow:()=>Promise<Record<string,TaskRow[]>>):Promise<TaskRow[]>{
 if(source==='issues'||source==='requests'&&['department supervisor','outlet supervisor','supervisor'].includes(role)){
  const payload=await workflow(),rows=payload[source]
  if(!Array.isArray(rows))throw new Error('Missing workflow records')
  return rows
 }
 const paths:Record<TaskSource,string>={
  requests:'store-requisitions',issues:'stock-issues',grns:'grns/unposted-queue',dispatch:'store-requisitions/fulfillment-queue',
  requisitions:'requisitions',orders:'purchase-orders',
  approvals:'purchase-orders/approval-inbox?approval_role='+encodeURIComponent(approvalLabels[role]||''),
  invoices:'supplier-invoices',payments:'supplier-payments',stockCounts:'stock-counts',departmentReturns:'store-returns',
 }
 return readBackendRecords(paths[source])
}

export default function ProcurementNextActions({onOpenFinance,financeData,onRefreshFinance}:{onOpenFinance?:(group:string)=>void;financeData?:{data:TaskData;loading:boolean;error:boolean};onRefreshFinance?:()=>void}={}){
 const app=useApp()
 const role=app.user.role.trim().toLowerCase()
 const plan=procurementPlan(role)
 const scope=workspaceScope(getSessionGeneration(),app.user,app.currentBranch,app.route)
 const [revision,setRevision]=useState(0)
 const [result,setResult]=useState<LoadState>({scope:'',status:'loading',data:{}})
 const eligible=!!plan&&!app.user.isSuperuser&&!!app.user.employeeId&&!!app.user.branchId
 const sourceKey=plan?.sources.join('|')||''
 useEffect(()=>{
  if(!eligible||!sourceKey||financeData)return
  const guard=captureSessionGuard()
  let active=true
  setResult({scope,status:'loading',data:{}})
  let workflowPromise:Promise<Record<string,TaskRow[]>>|undefined
  const workflow=()=>workflowPromise??=readBackendPayload<Record<string,TaskRow[]>>('store-requisitions/workflow')
  void Promise.all((sourceKey.split('|') as TaskSource[]).map(async source=>{
   try{return [source,await loadSource(source,role,workflow)] as const}
   catch{return [source,undefined] as const}
  })).then(entries=>{
   if(!active||!guard())return
   const data:TaskData={}
   for(const [key,rows] of entries)if(Array.isArray(rows))data[key]=rows
   setResult({scope,status:'ready',data})
  })
  return()=>{active=false}
 },[eligible,sourceKey,scope,role,revision,app.apiSyncedAt,!!financeData])
 if(!eligible||!plan)return null
 const loading=financeData?financeData.loading:result.scope!==scope||result.status!=='ready'
 const records=financeData?(financeData.error?{}:financeData.data):result.data
 const groups=loading?[]:buildRoleTasks(role,records,calendarDateInKampala(),app.user.id,app.user.employeeId||'').filter(group=>canAccessRoute(app.user,group.route))
 const priority=priorityTaskGroup(groups)
 const complete=!loading&&groups.length>0&&groups.every(group=>group.available)
 const unavailable=!loading&&(!groups.length||groups.some(group=>!group.available))
 const open=(group:RoleTaskGroup)=>{if(!canAccessRoute(app.user,group.route))return;if(group.route==='workflow-pay'&&onOpenFinance){onOpenFinance(group.key);return}app.navTo(group.route,group.action)}
 const canFallback=canAccessRoute(app.user,plan.fallback.route)
 const pending=groups.reduce((count,group)=>count+group.rows.length,0)
 return <section className="axis-next-actions" aria-label="Procurement next actions" aria-busy={loading}>
  <header className="axis-next-heading">
   <span className="axis-next-icon"><Icon name="assignment_turned_in" size={22}/></span>
   <div><small>Procurement &amp; stock · {plan.scope}</small><h2>Your next action</h2><p>{loading?'Checking current work queues…':priority?priority.title:complete?'No pending tasks in these confirmed queues.':unavailable?'Some task records could not be confirmed.':'Review the current work queue.'}</p></div>
   <button className="axis-next-refresh" type="button" aria-label="Refresh procurement tasks" title="Refresh procurement tasks" disabled={loading} onClick={()=>financeData?onRefreshFinance?.():setRevision(n=>n+1)}><Icon name="refresh" size={18}/></button>
   {!loading&&priority?<button type="button" className="axis-next-primary" data-testid="procurement-next-action" onClick={()=>open(priority)}>{priority.action}<Icon name="arrow_forward" size={16}/></button>
    :!loading&&complete&&canFallback?<button type="button" className="axis-next-primary" data-testid="procurement-next-action" onClick={()=>plan.fallback.route==='workflow-pay'&&onOpenFinance?onOpenFinance('match'):app.navTo(plan.fallback.route,plan.fallback.action)}>{plan.fallback.action}<Icon name="arrow_forward" size={16}/></button>:null}
  </header>
  {loading?<p className="axis-next-state" role="status">Loading authorised tasks. Counts will appear when records are confirmed.</p>:<>
   {unavailable&&<p className="axis-next-state" role="status">Some queues are unavailable or restricted. Confirm records before assuming all tasks are complete.</p>}
   {groups.length>0&&<div className="axis-next-queues" aria-label="Pending and overdue tasks">
    {groups.map(group=>{
     const overdue=group.rows.filter(row=>row.overdue).length
     return <article key={group.key} className="axis-next-queue">
      <button type="button" onClick={()=>open(group)} disabled={!group.available} className="axis-next-queue-button">
       <span><strong>{group.title}</strong><small>{group.available?overdue?overdue+' date'+(overdue===1?'':'s')+' passed':'Pending in this queue':'Unable to verify'}</small></span>
       <b>{group.available?group.rows.length:'—'}</b><Icon name="chevron_right" size={16}/>
      </button>
     </article>
    })}
   </div>}
   {groups.some(group=>group.available&&group.rows.length>0)&&<div className="axis-next-preview" aria-label="Pending task previews">
    {groups.filter(group=>group.available&&group.rows.length>0).map(group=><section key={group.key} className="axis-next-preview-group">
      <div className="axis-next-preview-head"><strong>{group.title}</strong>
        <button type="button" onClick={()=>open(group)}>Open queue <Icon name="arrow_forward" size={14}/></button>
      </div>
      <ul className="axis-next-records">
       {group.rows.slice(0,3).map(row=><li key={row.id}><strong>{row.reference}</strong><span>{row.detail}</span>
        {row.overdue&&<em data-tone="overdue">{row.deadlineLabel} passed · {prettyDate(row.deadline)}</em>}
        {!row.overdue&&row.deadline&&<small>{row.deadlineLabel}: {prettyDate(row.deadline)}</small>}
        {row.since&&<small>Recorded waiting since {prettyDate(row.since)}</small>}
        {!row.since&&!row.deadline&&<small>No waiting date available</small>}
       </li>)}
      </ul>
      {group.rows.length>3&&<small className="axis-next-more">+ {group.rows.length-3} more in queue</small>}
    </section>)}
   </div>}
   <p className="axis-next-footnote">{pending>0?'Review oldest and past-due records first. ':''}A passed date refers to the recorded request, delivery or invoice payment target, not an assumed approval deadline. Waiting dates are shown when available.</p>
  </>}
 </section>
}
