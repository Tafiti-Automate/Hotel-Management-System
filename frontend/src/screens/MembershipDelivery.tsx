import {promptAction} from '../lib/systemDialogs'
import { normalizeContactPhone, normalizeContactEmail } from '../lib/contactValidation'
import {useEffect,useState,type FormEvent,type ReactNode} from 'react'
import {createBackendRecord,readBackendPayload,errorMessage} from '../lib/api'
import {useApp} from '../state/AppContext'
import {roleKey} from '../lib/access'
import {Icon} from '../components/Icon'
import {reportingToday} from '../features/shared/profitabilityPeriod'
type RecordRow=Record<string,string|number|boolean|null>
type Payload=Record<string,RecordRow[]>
const s=(v:unknown)=>v==null?'':String(v)
const today=reportingToday
function useCentre(root:string){
 const [data,setData]=useState<Payload>({})
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 async function load(){setBusy(true);setError('');try{setData(await readBackendPayload<Payload>(root))}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 useEffect(()=>{void load()},[root])
 async function save(payload:Record<string,unknown>){
   if(busy)return false
   setBusy(true);setError('');setNotice('')
   try{const contact={...payload};if('phone' in contact)contact.phone=normalizeContactPhone(contact.phone,contact.action==='client');if('email' in contact)contact.email=normalizeContactEmail(contact.email);await createBackendRecord(root,contact);setNotice('Saved successfully.');await load();return true}catch(e){setError(errorMessage(e));return false}finally{setBusy(false)}
 }
 return {data,busy,error,notice,load,save}
}
function Panel({title,children}:{title:string;children:ReactNode}){return <section className="hs-panel" style={{marginBottom:16}}><div className="hs-panel-head"><h2>{title}</h2></div><div className="hs-panel-body">{children}</div></section>}
function Header({title,subtitle,busy,refresh}:{title:string;subtitle:string;busy:boolean;refresh:()=>void}){return <header className="tafiti-report-center-header"><div className="tafiti-report-center-heading"><span className="tafiti-report-center-icon"><Icon name="point_of_sale" size={22}/></span><div><h1>{title}</h1><p>{subtitle}</p></div></div><button className="hs-button" disabled={busy} onClick={refresh}>Refresh</button></header>}
function Select({name,label,rows,labelKey='name'}:{name:string;label:string;rows:RecordRow[];labelKey?:string}){return <label>{label}<select name={name} required defaultValue=""><option value="">Select {label.toLowerCase()}</option>{rows.map(r=><option key={s(r.id)} value={s(r.id)}>{s(r[labelKey])}</option>)}</select></label>}
function Input({name,label,type='text',optional=false,value,maxLength}:{name:string;label:string;type?:string;optional?:boolean;value?:string;maxLength?:number}){return <label>{label}<input name={name} type={name==='phone'?'tel':type} autoComplete={name==='phone'?'tel':name==='email'?'email':undefined} required={!optional} defaultValue={value} maxLength={maxLength} min={type==='number'?'0.01':undefined} step={type==='number'?'0.01':undefined}/></label>}
function Form({action,busy,save,children,label}:{action:string;busy:boolean;save:(v:Record<string,unknown>)=>Promise<boolean>;children:ReactNode;label:string}){
 async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const form=e.currentTarget;const values=Object.fromEntries(new FormData(form).entries());if(await save({...values,action}))form.reset()}
 return <form onSubmit={e=>void submit(e)}><fieldset disabled={busy} style={{border:0,padding:0,margin:0,display:'flex',flexWrap:'wrap',gap:12,alignItems:'end'}}>{children}<button className="hs-button hs-button-primary" type="submit">{label}</button></fieldset></form>
}
function Grid({rows,cols,actions}:{rows:RecordRow[];cols:[string,string][];actions?:(r:RecordRow)=>ReactNode}){
 return <div className="hs-table-wrap" style={{marginTop:12}}><table className="hs-table"><thead><tr>{cols.map(([key,label])=><th key={key}>{label}</th>)}{actions&&<th>Actions</th>}</tr></thead><tbody>{rows.map(r=><tr key={s(r.id)}>{cols.map(([key])=><td key={key}>{s(r[key])||'—'}</td>)}{actions&&<td>{actions(r)}</td>}</tr>)}</tbody></table>{!rows.length&&<p className="hs-empty">No records found.</p>}</div>
}
export function MembershipCentre(){
 const app=useApp(),role=roleKey(app.user),c=useCentre('hospitality-membership-centre')
 const finance=['financial manager','general manager'].includes(role),write=role==='financial manager'
 const members=(c.data.members||[]).filter(m=>m.active===true),plans=(c.data.plans||[]).filter(p=>p.active===true),invoices=c.data.invoices||[],visits=c.data.visits||[]
 const invoiceChoices=invoices.filter(i=>i.status==='posted'&&Number(i.balance)>0).map(i=>({...i,name:s(i.member)+' · '+s(i.plan)+' · UGX '+s(i.balance)}))
 return <section className="enterprise-workspace tafiti-report-center"><Header title="Membership Centre" subtitle="Membership master, attendance and controlled subscription billing." busy={c.busy} refresh={()=>void c.load()}/>
 {c.error&&<p role="alert" className="fr-error">{c.error}</p>}{c.notice&&<p role="status">{c.notice}</p>}
 <Panel title="Member register">{role!=='general manager'&&<Form action="register" label="Register member" busy={c.busy} save={c.save}><Input name="name" label="Full name" maxLength={200}/><Input name="membership_number" label="Membership number" maxLength={40}/><Input name="phone" label="Phone" optional maxLength={30}/><Input name="email" label="Email" type="email" optional/></Form>}<Grid rows={c.data.members||[]} cols={[['name','Member'],['active','Active']]}/></Panel>
 <Panel title="Attendance register"><Form action="check-in" label="Check in member" busy={c.busy} save={c.save}><Select name="member" label="Member" rows={members}/><Select name="outlet" label="Outlet" rows={c.data.outlets||[]}/></Form><Grid rows={visits} cols={[['member','Member'],['outlet','Outlet'],['checked_in','Checked in'],['checked_out','Checked out']]} actions={r=>!r.checked_out?<button className="hs-button" disabled={c.busy} onClick={()=>void c.save({action:'check-out',id:r.id})}>Check out</button>:null}/></Panel>
 {finance&&<><Panel title="Membership plans">{write&&<Form action="plan" label="Create plan" busy={c.busy} save={c.save}><Input name="name" label="Plan name" maxLength={100}/><Input name="fee" label="Fee (UGX)" type="number"/><label>Duration (days)<input name="duration_days" type="number" required min="1" max="3660" step="1"/></label></Form>}<Grid rows={c.data.plans||[]} cols={[['name','Plan'],['fee','Fee UGX'],['duration_days','Duration (days)'],['active','Active']]}/></Panel>
 <Panel title="Subscription invoices"><p>Prepare an invoice against deferred membership fees, not earned revenue. General Manager approves and Finance posts in Journal Register. Approved operational mappings supply accounts when codes are left blank. Tax and revenue recognition must be handled by Finance separately.</p>{write&&<Form action="invoice" label="Prepare invoice journal" busy={c.busy} save={c.save}><Select name="member" label="Member" rows={members}/><Select name="plan" label="Plan" rows={plans}/><Input name="start" label="Coverage starts" type="date" value={today()}/><Input name="due" label="Due date" type="date" value={today()}/><Input name="business_date" label="Invoice date" type="date" value={today()}/><Input name="receivable" label="Receivables code (if unmapped)" optional/><Input name="deferred" label="Deferred fee code (if unmapped)" optional/><label>Accounting evidence<textarea required minLength={12} maxLength={500} name="evidence"/></label></Form>}<Grid rows={invoices} cols={[['member','Member'],['plan','Plan'],['start','From'],['end','To'],['due','Due'],['amount','Fee UGX'],['paid','Posted paid'],['balance','Outstanding'],['status','Journal status']]}/></Panel>
 <Panel title="Verified membership payments"><p>Record externally verified bank, mobile-money or card funds. Use approved channel mappings or explicitly enter an approved cash-equivalent account if unmapped. This is not a payment gateway or till receipt. The payment is counted only after independent approval and posting.</p>{write&&<Form action="receipt" label="Prepare payment journal" busy={c.busy} save={c.save}><Select name="invoice" label="Posted invoice" rows={invoiceChoices}/><Input name="reference" label="Unique payment reference"/><Input name="amount" label="Amount UGX" type="number"/><label>Channel<select name="method" required><option value="bank">Bank</option><option value="mobile_money">Mobile money</option><option value="card">Card</option></select></label><Input name="business_date" label="Payment date" type="date" value={today()}/><Input name="account" label="Cash-equivalent code (if unmapped)" optional/><label>Statement evidence<textarea name="evidence" required minLength={12} maxLength={500}/></label><label><input type="checkbox" name="verified" value="true" required/> Funds verified; no duplicate posting</label></Form>}<Grid rows={c.data.receipts||[]} cols={[['member','Member'],['reference','Reference'],['amount','Amount UGX'],['method','Channel'],['date','Date'],['status','GL status']]}/><button className="hs-button" onClick={()=>app.navTo('financial-reports','Financial Reports')}>Open Financial Reports / Journal Register</button><button className="hs-button" onClick={()=>app.navTo('pos-report-centre','Point of Sale Reports')}>Open POS Reports</button></Panel></>}
 </section>
}
export function DeliveryCentre(){
 const app=useApp(),write=roleKey(app.user)==='bar supervisor',c=useCentre('hospitality-delivery-centre')
 const clients=c.data.clients||[]
 return <section className="enterprise-workspace tafiti-report-center"><Header title="Delivery Centre" subtitle="Register delivery customers and track separately linked POS orders." busy={c.busy} refresh={()=>void c.load()}/>
 {c.error&&<p role="alert" className="fr-error">{c.error}</p>}{c.notice&&<p role="status">{c.notice}</p>}
 <Panel title="Delivery clients">{write&&<Form action="client" label="Register client" busy={c.busy} save={c.save}><Input name="name" label="Client name" maxLength={180}/><Input name="phone" label="Phone" maxLength={30}/><Input name="address" label="Address" maxLength={500}/></Form>}<Grid rows={clients} cols={[['name','Client'],['phone','Phone'],['address','Address']]}/></Panel>
 <Panel title="Delivery orders"><p>Create a separate walk-in POS check first, without a room or table. Link it here. Dispatch requires a native cash or approved credit settlement; cash on delivery is not supported.</p>{write&&<Form action="order" label="Register delivery" busy={c.busy} save={c.save}><Select name="check" label="POS check" rows={c.data.checks||[]}/><Select name="client" label="Client" rows={clients}/><Input name="address" label="Delivery address override" optional maxLength={500}/></Form>}<Grid rows={c.data.orders||[]} cols={[['check','POS check'],['outlet','Outlet'],['client','Client'],['address','Address'],['status','Status'],['driver','Driver'],['dispatched','Dispatched'],['delivered','Delivered'],['note','Note']]} actions={write?r=><>{r.status==='pending'&&<><button className="hs-button" disabled={c.busy} onClick={async ()=>{const driver=(await promptAction('Driver / courier name'));if(driver?.trim())void c.save({action:'dispatch',id:r.id,driver:driver.trim()})}}>Dispatch</button><button className="hs-button" disabled={c.busy} onClick={async ()=>{const note=(await promptAction('Cancellation reason'));if(note?.trim())void c.save({action:'cancel',id:r.id,note:note.trim()})}}>Cancel</button></>}{r.status==='dispatched'&&<button className="hs-button" disabled={c.busy} onClick={async ()=>{const note=(await promptAction('Delivery confirmation / proof reference'));if(note?.trim())void c.save({action:'deliver',id:r.id,note:note.trim()})}}>Mark delivered</button>}</>:undefined}/></Panel>
 </section>
}
