import {useEffect,useState,type FormEvent,type ReactNode} from 'react'
import {createBackendRecord,readBackendPayload,errorMessage} from '../lib/api'
import {useApp} from '../state/AppContext'
import {roleKey} from '../lib/access'
import {reportingToday} from '../features/shared/profitabilityPeriod'
type Option={id:string;name:string}
type Plan=Option&{gross:string;tax_rate:string;valid_from:string;valid_to:string;active:boolean}
type Booking=Option&{arrival:string;departure:string;rate:string|null}
type Night={id:string;night:string;gross:string;net:string;tax:string;status:string}
type Folio=Option&{accommodation:string;pos:string;applied:string;posted_balance:string;pending_charges:string;unapplied_deposits:string;pending_deposits:string;pending_allocations:string;missing_nights:number;status:string;overstay:boolean;agreed_rate:string|null;nights:Night[]}
type Payload={room_types:Option[];plans:Plan[];reservations:Booking[];folios:Folio[]}
const root='hospitality-accommodation-billing'
const money=(v:string|null)=>v==null?'—':Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
function yesterday(){const d=new Date(reportingToday()+'T12:00:00Z');d.setUTCDate(d.getUTCDate()-1);return d.toISOString().slice(0,10)}
function Panel({title,children}:{title:string;children:ReactNode}){return <section className="hs-panel" style={{marginBottom:16}}><header className="hs-panel-head"><h2>{title}</h2></header><div className="hs-panel-body">{children}</div></section>}
function Select({name,label,options}:{name:string;label:string;options:Option[]}){return <label>{label}<select name={name} required defaultValue=""><option value="">Select {label.toLowerCase()}</option>{options.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label>}
function Field({name,label,type='text',value,optional=false,min,max}:{name:string;label:string;type?:string;value?:string;optional?:boolean;min?:string;max?:string}){return <label>{label}<input name={name} type={type} defaultValue={value} required={!optional} min={min} max={max} step={type==='number'?'0.01':undefined}/></label>}
function Form({action,label,busy,save,children}:{action:string;label:string;busy:boolean;save:(payload:Record<string,unknown>)=>Promise<boolean>;children:ReactNode}){
 async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const form=e.currentTarget;const body=Object.fromEntries(new FormData(form).entries());if(await save({...body,action}))form.reset()}
 return <form onSubmit={e=>void submit(e)}><fieldset disabled={busy} style={{border:0,padding:0,margin:0,display:'flex',flexWrap:'wrap',alignItems:'end',gap:12}}>{children}<button className="hs-button hs-button-primary" type="submit">{label}</button></fieldset></form>
}
export default function AccommodationBilling(){
 const app=useApp(),role=roleKey(app.user),write=role==='financial manager',finance=write||role==='general manager'
 const [data,setData]=useState<Payload>({room_types:[],plans:[],reservations:[],folios:[]})
 const [selected,setSelected]=useState('')
 const [search,setSearch]=useState('')
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 async function load(){setBusy(true);setError('');try{setData(await readBackendPayload<Payload>(root))}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 useEffect(()=>{void load()},[])
 async function save(payload:Record<string,unknown>){if(busy)return false;setBusy(true);setError('');setNotice('');try{const response=await createBackendRecord(root,payload);setNotice(payload.action==='night'?String(response.created)+' nightly charge journal(s) prepared. GM approval and Finance posting required.':'Saved successfully.');await load();return true}catch(e){setError(errorMessage(e));return false}finally{setBusy(false)}}
 const folio=data.folios.find(r=>r.id===selected)
 const bookings=data.reservations.filter(r=>r.rate===null)
 const matching=data.folios.filter(r=>r.name.toLowerCase().includes(search.toLowerCase().trim()))
 return <section className="enterprise-workspace tafiti-report-center">
 <header className="tafiti-report-center-header"><div className="tafiti-report-center-heading"><div><h1>Accommodation Billing</h1><p>Contracted room rates, completed nightly charges and guest folio balances.</p></div></div><button className="hs-button" disabled={busy} onClick={()=>void load()}>Refresh</button></header>
 {error&&<p className="fr-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
 <Panel title="Room rate plans">{write&&<><p>Configure approved tax-inclusive nightly rates. Create separate corporate, seasonal and promotional plans.</p><Form action="rate" label="Create rate plan" busy={busy} save={save}><Select name="room_type" label="Room type" options={data.room_types}/><Field name="name" label="Rate plan name"/><Field name="gross" label="Nightly rate UGX (incl. tax)" type="number" min="0.01"/><Field name="tax_rate" label="Approved tax rate (%)" type="number" min="0" max="100"/><Field name="valid_from" label="Valid from" type="date"/><Field name="valid_to" label="Valid through" type="date"/></Form></>}
 <div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Plan / Room type</th><th>Rate (UGX)</th><th>Tax %</th><th>Valid from</th><th>Valid through</th></tr></thead><tbody>{data.plans.map(r=><tr key={r.id}><td>{r.name}</td><td>{money(r.gross)}</td><td>{r.tax_rate}</td><td>{r.valid_from}</td><td>{r.valid_to}</td></tr>)}</tbody></table>{!data.plans.length&&<p className="hs-empty">No rate plans configured.</p>}</div></Panel>
 <Panel title="Agreed reservation rates">{write&&<><p>Confirm the booking contract. Contracted dates, guest and room cannot be edited through the booking form until a rate amendment workflow is available.</p><Form action="agree" label="Confirm agreed rate" busy={busy} save={save}><Select name="reservation" label="Reservation" options={bookings}/><Select name="plan" label="Rate plan" options={data.plans.filter(r=>r.active).map(r=>({...r,name:r.name+' · UGX '+money(r.gross)}))}/><label>Booking agreement evidence<textarea name="evidence" required minLength={12} maxLength={250}/></label></Form></>}
 <div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Reservation / Guest</th><th>Arrival</th><th>Departure</th><th>Agreed rate (UGX)</th></tr></thead><tbody>{data.reservations.map(r=><tr key={r.id}><td>{r.name}</td><td>{r.arrival}</td><td>{r.departure}</td><td>{r.rate===null?'Not agreed':money(r.rate)}</td></tr>)}</tbody></table></div></Panel>
 <Panel title="Nightly accommodation charges">{write?<><p>Prepare completed occupied nights on open folios. Duplicate nights are skipped. Review and post journals in Journal Register.</p><Form action="night" label="Prepare completed nights" busy={busy} save={save}><Select name="folio" label="Guest folio" options={data.folios.filter(r=>r.agreed_rate!==null)}/><Field name="through" label="Charge nights through" type="date" value={yesterday()} max={yesterday()}/><Field name="receivable" label="Guest receivables GL code"/><Field name="revenue" label="Room revenue GL code"/><Field name="tax_account" label="Tax liability GL code (if taxable)" optional/></Form></>:<p>Finance prepares accommodation journals; the General Manager approves them independently.</p>}{finance&&<button className="hs-button" onClick={()=>app.navTo('financial-reports','Financial Reports')}>Open Financial Reports / Journal Register</button>}</Panel>
 <Panel title="Guest folio balances"><p>Posted charges and posted deposit applications only. Pending charges and unapplied deposits are separate. This is not a final invoice or checkout clearance.</p><label>Find guest or reservation<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search folios…"/></label><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Guest / Reservation</th><th>Accommodation</th><th>POS charges</th><th>Deposits applied</th><th>Posted balance (UGX)</th><th>Pending charges</th><th>Unapplied deposits</th><th>Missing nights</th><th>Details</th></tr></thead><tbody>{matching.map(r=><tr key={r.id}><td>{r.name}{r.overstay&&<small style={{display:'block'}}>Departure due — review stay</small>}</td>{[r.accommodation,r.pos,r.applied,r.posted_balance,r.pending_charges,r.unapplied_deposits].map((v,i)=><td key={i} style={{textAlign:'right',fontVariantNumeric:'tabular-nums'}}>{money(v)}</td>)}<td>{r.missing_nights}</td><td><button className="hs-button" onClick={()=>setSelected(r.id)}>View nights</button></td></tr>)}</tbody></table>{!matching.length&&<p className="hs-empty">No open folios match.</p>}</div>
 {folio&&<><h3>{folio.name}</h3><p>Pending deposits: UGX {money(folio.pending_deposits)} · Pending allocations: UGX {money(folio.pending_allocations)}</p><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Night</th><th>Gross UGX</th><th>Net UGX</th><th>Tax UGX</th><th>Journal status</th></tr></thead><tbody>{folio.nights.map(n=><tr key={n.id}><td>{n.night}</td><td>{money(n.gross)}</td><td>{money(n.net)}</td><td>{money(n.tax)}</td><td>{n.status}</td></tr>)}</tbody></table></div><button className="hs-button" onClick={()=>setSelected('')}>Close details</button></>}
 </Panel><p className="hs-notice hs-notice-info">Guest payments, accommodation deposit allocation, final checkout and full financial night audit are not enabled in this increment.</p>
 </section>
}
