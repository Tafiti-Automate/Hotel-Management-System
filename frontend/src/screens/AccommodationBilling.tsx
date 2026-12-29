import {notifyAction, confirmAction} from '../lib/systemDialogs'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import {useEffect,useState,type FormEvent,type ReactNode} from 'react'
import {createBackendRecord,readBackendPayload,errorMessage,getSessionGeneration} from '../lib/api'
import {useApp} from '../state/AppContext'
import {roleKey} from '../lib/access'
import {reportingToday} from '../features/shared/profitabilityPeriod'
type Option={id:string;name:string}
type Plan=Option&{room_type?:string;gross:string;tax_rate:string;valid_from:string;valid_to:string;active:boolean}
type Booking=Option&{room_type?:string;room?:string;status?:string;arrival:string;departure:string;rate:string|null;has_agreement?:boolean;agreed_rate_schedule?:{night:string;gross:string;net:string;tax:string;tax_rate:string}[];contracted_total?:string|null}
type Night={id:string;night:string;gross:string;net:string;tax:string;status:string}
type Charge={id:string;kind:'night'|'pos';label:string;gross:string;outstanding:string;status:string;billing_routed?:boolean}
type Deposit={id:string;reference:string;available:string;status:string}
type Settlement={id:string;reference:string;kind:string;amount:string;status:string}
type Folio=Option&{reservation_id?:string;room?:string;arrival?:string;departure?:string;payments:string;pending_payments:string;checkout_blockers:string[];charges:Charge[];deposits:Deposit[];settlements:Settlement[];accommodation:string;pos:string;applied:string;posted_balance:string;pending_charges:string;unapplied_deposits:string;pending_deposits:string;pending_allocations:string;missing_nights:number;status:string;overstay:boolean;agreed_rate:string|null;has_agreement?:boolean;agreed_rate_schedule?:{night:string;gross:string;net:string;tax:string;tax_rate:string}[];contracted_total?:string|null;nights:Night[]}
type Departure={id:string;room:string;closed_at:string;statement:Folio}
type Payload={room_types:Option[];plans:Plan[];reservations:Booking[];folios:Folio[];departures:Departure[]}
const root='hospitality-accommodation-billing'
const money=(v:string|null)=>v==null?'—':Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
const knownZero=(v:unknown)=>typeof v==='string'&&v.trim()!==''&&Number(v)===0
function previousDay(day:string){const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()-1);return d.toISOString().slice(0,10)}
function yesterday(){return previousDay(reportingToday())}
async function printDeparture(d:Departure){
 const win=window.open('','_blank','width=900,height=720');if(!win){(await notifyAction('Allow pop-ups to print the statement.'));return}
 const doc=win.document
 doc.title='Guest statement'
 const style=doc.createElement('style');style.textContent='body{font:14px Arial;color:#17324d;padding:28px}table{width:100%;border-collapse:collapse;margin:16px 0}td,th{padding:8px;border-bottom:1px solid #ccc;text-align:left}td:last-child{text-align:right}';doc.head.append(style)
 function add(tag:string,value:string){const node=doc.createElement(tag);node.textContent=value;doc.body.append(node)}
 function table(rows:string[][]){const t=doc.createElement('table');for(const row of rows){const tr=t.insertRow();for(const value of row)tr.insertCell().textContent=value}doc.body.append(t)}
 add('h1','Guest checkout statement');add('p','Internal statement · Not a fiscal tax invoice')
 add('h2',d.statement.name);add('p','Room '+d.room+' · '+new Date(d.closed_at).toLocaleString('en-UG'))
 table([['Charge','UGX'],...d.statement.charges.map(c=>[c.kind+' · '+c.label,money(c.gross)]),['Accommodation total',money(d.statement.accommodation)],['POS total',money(d.statement.pos)],['Deposits applied',money(d.statement.applied)],['Bank payments',money(d.statement.payments)],['Final balance',money(d.statement.posted_balance)]])
 table([['Settlement reference','UGX'],...d.statement.settlements.map(s=>[s.reference,money(s.amount)])])
 win.focus();win.print()
}
function Panel({title,children}:{title:string;children:ReactNode}){return <section className="hs-panel" style={{marginBottom:16}}><header className="hs-panel-head"><h2>{title}</h2></header><div className="hs-panel-body">{children}</div></section>}
function Select({name,label,options}:{name:string;label:string;options:Option[]}){return <label>{label}<select name={name} required defaultValue=""><option value="">Select {label.toLowerCase()}</option>{options.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label>}
function Field({name,label,type='text',value,optional=false,min,max}:{name:string;label:string;type?:string;value?:string;optional?:boolean;min?:string;max?:string}){return <label>{label}<input name={name} type={type} defaultValue={value} required={!optional} min={min} max={max} step={type==='number'?'0.01':undefined}/></label>}
function Form({action,label,busy,save,children}:{action:string;label:string;busy:boolean;save:(payload:Record<string,unknown>)=>Promise<boolean>;children:ReactNode}){
 async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const form=e.currentTarget;const body=Object.fromEntries(new FormData(form).entries());if(await save({...body,action}))form.reset()}
 return <form onSubmit={e=>void submit(e)}><fieldset disabled={busy} style={{border:0,padding:0,margin:0,display:'flex',flexWrap:'wrap',alignItems:'end',gap:12}}>{children}<button className="hs-button hs-button-primary" type="submit">{label}</button></fieldset></form>
}
export default function AccommodationBilling(){
 const app=useApp(),role=roleKey(app.user),write=role==='financial manager',finance=write||role==='general manager'
 const [data,setData]=useState<Payload>({room_types:[],plans:[],reservations:[],folios:[],departures:[]})
 const [selected,setSelected]=useState('')
 const [tab,setTab]=useState<'folios'|'rates'|'nights'|'departures'>('folios')
 const [actionDialog,setActionDialog]=useState<'rate'|'agree'|'night'|null>(null)
 const [bookingId,setBookingId]=useState('')
 const [nightFolio,setNightFolio]=useState('')

 const [target,setTarget]=useState('')
 const frontOffice=['front office manager','receptionist'].includes(role)
 const [search,setSearch]=useState('')
 const [busy,setBusy]=useState(false)
 const [loaded,setLoaded]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 async function load(){setBusy(true);setError('');try{const result=await readBackendPayload<Payload>(root);if(!result||!['room_types','plans','reservations','folios','departures'].every(key=>Array.isArray(result[key as keyof Payload])))throw new Error('Billing records could not be read. Refresh to retry.');setData(result);setLoaded(true)}catch(e){setError(errorMessage(e))}finally{setBusy(false)}}
 useEffect(()=>{void load()},[])
 const focus=app.frontOfficeFocus
 useEffect(()=>{
  if(!focus||focus.route!=='accommodation-billing')return
  if(focus.scope===[getSessionGeneration(),app.user.id,app.user.branchId,app.currentBranch].join('|')&&focus.kind==='folio'&&focus.id){setTab('folios');setSelected(focus.id);setSearch('')}
  if(focus.kind==='folio'&&!focus.id)setTab('departures')
  app.consumeFrontOfficeFocus()
 },[focus])
 async function save(payload:Record<string,unknown>){if(busy)return false;setBusy(true);setError('');setNotice('');try{const response=await createBackendRecord(root,payload);setNotice(payload.action==='night'?String(response.created)+' nightly charge journal(s) prepared. GM approval and Finance posting required.':'Saved successfully.');await load();if(payload.action==='checkout'){setSelected('');setTab('departures')}else if(['rate','agree','night'].includes(String(payload.action)))setActionDialog(null);return true}catch(e){setError(errorMessage(e));return false}finally{setBusy(false)}}
 const folio=data.folios.find(r=>r.id===selected)
 const payable=folio?.charges.find(c=>c.id===target&&c.status==='posted'&&Number(c.outstanding)>0&&!c.billing_routed)
 const bookings=data.reservations.filter(r=>r.rate===null&&!r.has_agreement)
 const matching=data.folios.filter(r=>(r.name+' '+(r.room||'')).toLowerCase().includes(search.toLowerCase().trim()))
 const pendingRates=bookings.length
 const missing=data.folios.filter(r=>r.missing_nights>0)
 const pending=data.folios.filter(r=>[r.pending_charges,r.pending_payments,r.pending_allocations,r.pending_deposits].some(v=>Number(v)>0))
 const due=data.folios.filter(r=>r.departure===reportingToday()||r.overstay)
 const selectedBooking=bookings.find(r=>r.id===bookingId)
 const eligiblePlans=data.plans.filter(p=>p.active&&selectedBooking&&p.room_type===selectedBooking.room_type&&p.valid_from<=selectedBooking.arrival&&p.valid_to>=previousDay(selectedBooking.departure))
 const nextStep=(r:Folio)=>{
  if(!r.has_agreement&&r.agreed_rate===null)return 'Finance: confirm rate'
  if(r.missing_nights>0)return 'Finance: prepare nights'
  if([r.pending_charges,r.pending_payments,r.pending_allocations,r.pending_deposits].some(v=>Number(v)>0))return 'Finance / GM: post journals'
  if(Number(r.posted_balance)>0)return 'Settle outstanding balance'
  if(Number(r.unapplied_deposits)>0)return 'Finance: apply deposit'
  if(r.departure&&r.departure>reportingToday())return 'In house · departure not due'
  return r.checkout_blockers.length?'Review departure clearance':'Ready for checkout'
 }
 const openAction=(action:'rate'|'agree'|'night',id='')=>{setError('');setNotice('');setActionDialog(action);if(action==='agree')setBookingId(id);if(action==='night')setNightFolio(id)}
 const closeAction=()=>{if(!busy){setActionDialog(null);setError('')}}

 if(!loaded)return <section className="enterprise-workspace tafiti-report-center">
 <header className="tafiti-report-center-header"><div className="tafiti-report-center-heading"><div><h1>Accommodation Billing</h1><p>Contracted room rates, completed nightly charges and guest folio balances.</p></div></div></header>
 <section className="neo-data-state" role={error?'alert':'status'} aria-live="polite">
 <h2>{error?'Billing records unavailable':'Loading accommodation billing'}</h2>
 <p>{error||'Retrieving authorized room rates, guest folios and checkout records.'}</p>
 {error&&!busy&&<button type="button" onClick={()=>void load()}>Retry billing records</button>}
 </section>
 </section>
 return <section className="enterprise-workspace tafiti-report-center">
 <header className="tafiti-report-center-header"><div className="tafiti-report-center-heading"><div><h1>Accommodation Billing</h1><p>Contracted room rates, completed nightly charges and guest folio balances.</p></div></div><button className="hs-button" disabled={busy} onClick={()=>void load()}>Refresh</button></header>
 {!folio&&<>{error&&<p className="fr-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}</>}
 <div className="axis-billing-summary">
  {([{label:'Open guest folios',count:data.folios.length,target:'folios'},{label:'Rates awaiting agreement',count:pendingRates,target:'rates'},{label:'Folios missing nights',count:missing.length,target:'nights'},{label:'Folios awaiting journals',count:pending.length,target:'nights'},{label:'Departures due / overdue',count:due.length,target:'folios'}] as const).map(k=><button key={k.label} type="button" className="hs-panel axis-billing-kpi" onClick={()=>setTab(k.target)}><small>{k.label}</small><strong>{busy&&!data.folios.length?'…':k.count}</strong></button>)}
 </div>
 <nav className="hs-inline-actions axis-billing-tabs" aria-label="Accommodation billing sections">{([['folios','Guest folios & checkout'],['rates','Rate plans & agreements'],['nights','Completed nights & Finance'],['departures','Completed departures']] as const).map(([key,label])=><button type="button" key={key} aria-pressed={tab===key} className={'hs-button '+(tab===key?'hs-button-primary':'')} onClick={()=>{setTab(key);setError('');setNotice('')}}>{label}</button>)}</nav>
 {tab==='rates'&&<>
 <Panel title="Agreed reservation rates"><p>Reservations with no agreement cannot be billed. Finance may confirm a rate from an approved plan; already agreed prices are immutable.</p>
 <div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Reservation / Guest</th><th>Arrival</th><th>Departure</th><th>Agreed rate (UGX)</th><th>Next action</th></tr></thead><tbody>{data.reservations.map(r=><tr key={r.id}><td>{r.name}<small className="axis-reservation-guest">{r.room?'Room '+r.room+' · ':''}{r.status?.replaceAll('_',' ')}</small></td><td>{r.arrival}</td><td>{r.departure}</td><td>{r.rate===null?(r.has_agreement?'Dated contract · total '+money(r.contracted_total||null):'Pending Finance confirmation'):money(r.rate)}</td><td>{r.rate===null&&!r.has_agreement?(write?<button type="button" className="hs-button hs-button-primary" onClick={()=>openAction('agree',r.id)} disabled={busy}>Confirm rate</button>:<span className="hs-pill">Finance action required</span>):<span className="hs-pill">Rate agreed</span>}</td></tr>)}</tbody></table></div></Panel>
 <Panel title="Room rate plans">{write&&<button className="hs-button hs-button-primary" disabled={busy} onClick={()=>openAction('rate')}>+ Create rate plan</button>}<p>Approved fixed tax-inclusive room rates. Use Reservations & Rates for seasonal, corporate and package plans.</p>
 <div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Plan / Room type</th><th>Rate (UGX)</th><th>Tax %</th><th>Valid from</th><th>Valid through</th></tr></thead><tbody>{data.plans.map(r=><tr key={r.id}><td>{r.name}</td><td>{money(r.gross)}</td><td>{r.tax_rate}</td><td>{r.valid_from}</td><td>{r.valid_to}</td></tr>)}</tbody></table>{!data.plans.length&&<p className="hs-empty">No rate plans configured.</p>}</div></Panel>
 </>}
 {tab==='nights'&&<Panel title="Completed nightly charges and journals"><p>Finance prepares completed nights; the General Manager approves independently, then Finance posts. Current/future nights are not due yet.</p>
 <div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Guest / Reservation</th><th>Agreement</th><th>Missing completed nights</th><th>Pending charge journals UGX</th><th>Next action</th></tr></thead><tbody>{data.folios.map(f=><tr key={f.id}><td>{f.name}</td><td>{f.has_agreement||f.agreed_rate!==null?'Confirmed':'Missing rate'}</td><td>{f.missing_nights}</td><td>{money(f.pending_charges)}</td><td>{!f.has_agreement&&f.agreed_rate===null?<button className="hs-button" onClick={()=>setTab('rates')}>Review rates</button>:f.missing_nights>0?(write?<button className="hs-button hs-button-primary" disabled={busy} onClick={()=>openAction('night',f.id)}>Prepare nights</button>:<span>Finance prepares nights</span>):Number(f.pending_charges)>0?<span>Awaiting approval / posting</span>:<span>No completed nights to prepare</span>}</td></tr>)}</tbody></table>{!data.folios.length&&<p className="hs-empty">No open folios.</p>}</div>
 {finance&&<button className="hs-button" onClick={()=>app.navTo('financial-reports','Financial Reports')}>Open Journal Register</button>}
 </Panel>}
 {actionDialog&&<FrontOfficeDialog title={actionDialog==='rate'?'Create approved room rate':actionDialog==='agree'?'Confirm agreed reservation rate':'Prepare completed nights'} busy={busy} onClose={closeAction} footer={<button className="hs-button" disabled={busy} onClick={closeAction}>Close</button>}>
 {error&&<p className="fr-error" role="alert">{error}</p>}
 {actionDialog==='rate'&&<Form action="rate" label="Create rate plan" busy={busy} save={save}><Select name="room_type" label="Room type" options={data.room_types}/><Field name="name" label="Rate plan name"/><Field name="gross" label="Nightly rate UGX (incl. tax)" type="number" min="0.01"/><Field name="tax_rate" label="Approved tax rate (%)" type="number" min="0" max="100"/><Field name="valid_from" label="Valid from" type="date"/><Field name="valid_to" label="Valid through" type="date"/></Form>}
 {actionDialog==='agree'&&<><p>{selectedBooking?.name} · Room {selectedBooking?.room||'Unassigned'} · {selectedBooking?.arrival} to {selectedBooking?.departure}</p>{!eligiblePlans.length?<p className="hs-notice hs-notice-info">No active fixed rate covers this room and every contracted night. Configure a suitable rate plan first.</p>:<Form action="agree" label="Confirm agreed rate" busy={busy} save={save}><input type="hidden" name="reservation" value={bookingId}/><Select name="plan" label="Eligible rate plan" options={eligiblePlans.map(r=>({...r,name:r.name+' · UGX '+money(r.gross)}))}/><label>Booking agreement evidence<textarea name="evidence" required minLength={12} maxLength={250}/></label></Form>}</>}
 {actionDialog==='night'&&<><p>{data.folios.find(f=>f.id===nightFolio)?.name}</p><p>Prepare only completed nights. Existing charges will not be duplicated. Approved account mappings take priority.</p><Form action="night" label="Prepare completed nights" busy={busy} save={save}><input type="hidden" name="folio" value={nightFolio}/><Field name="through" label="Charge nights through" type="date" value={yesterday()} max={yesterday()}/><Field name="receivable" label="Guest receivables GL code (if unmapped)" optional/><Field name="revenue" label="Room revenue GL code (if unmapped)" optional/><Field name="tax_account" label="Tax liability GL code (if taxable and unmapped)" optional/></Form></>}
 </FrontOfficeDialog>}
 {tab==='folios'&&<Panel title="Guest folio balances"><p>See the next required step for each guest. A zero posted balance is not clearance when rates or charges are missing.</p><label>Find guest or reservation<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search folios…"/></label><div className="hs-table-wrap"><table className="hs-table axis-billing-register"><thead><tr><th>Guest / Room</th><th>Departure</th><th>Posted balance (UGX)</th><th>Next action</th><th>Details</th></tr></thead><tbody>{matching.map(r=><tr key={r.id}><td><strong>{r.name}</strong>{r.room&&<small className="axis-reservation-guest">Room {r.room}</small>}</td><td>{r.departure||'—'}{r.overstay&&<small className="axis-reservation-guest">Overdue</small>}</td><td><strong>{money(r.posted_balance)}</strong>{Number(r.pending_charges)>0&&<small className="axis-reservation-guest">Pending charges: UGX {money(r.pending_charges)}</small>}</td><td>{nextStep(r)}</td><td><button className="hs-button" onClick={()=>{setSelected(r.id);setTarget('')}}>Open folio</button></td></tr>)}</tbody></table>{!matching.length&&<p className="hs-empty">No open folios match.</p>}</div>
 </Panel>}
 {folio&&<FrontOfficeDialog title={'Guest folio · '+folio.name} subtitle="Review charges, balances and checkout clearance." wide busy={busy} onClose={()=>{setSelected('');setTarget('')}}>
 {error&&<p className="fr-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
 {!folio.has_agreement&&folio.agreed_rate===null&&<p className="hs-notice hs-notice-info">No agreed room rate yet. Finance must confirm the contract before room charges can be prepared. <button type="button" className="hs-button" onClick={()=>{setSelected('');setTab('rates')}}>Review rate agreement</button></p>}
 <div className="axis-folio-overview" id="axis-fo-folio-detail"><div><span>Guest folio</span><h3>{folio.name}</h3></div><div className="axis-folio-amount"><small>Accommodation (posted)</small><strong>UGX {money(folio.accommodation)}</strong></div><div className="axis-folio-amount"><small>POS charges (posted)</small><strong>UGX {money(folio.pos)}</strong></div><div className="axis-folio-amount"><small>Outstanding posted balance</small><strong>UGX {money(folio.posted_balance)}</strong></div></div><div className="axis-fb-service-steps" aria-label="Guest folio clearance"><span data-done={true}>Guest folio open</span><span data-done={Boolean(folio.has_agreement||folio.agreed_rate!==null)}>Rate agreed</span><span data-done={Boolean(folio.has_agreement||folio.agreed_rate!==null)&&knownZero(folio.pending_charges)&&folio.missing_nights===0}>Completed charges posted</span><span data-done={Boolean(folio.has_agreement||folio.agreed_rate!==null)&&folio.missing_nights===0&&knownZero(folio.pending_charges)&&knownZero(folio.posted_balance)&&knownZero(folio.pending_payments)&&knownZero(folio.pending_allocations)&&knownZero(folio.unapplied_deposits)&&knownZero(folio.pending_deposits)}>Financial balance cleared</span><span data-done={!folio.checkout_blockers.length}>{folio.checkout_blockers.length?'Checkout checks pending':'Checkout checks clear'}</span></div>{Boolean(folio.agreed_rate_schedule?.length)&&<><p>Contracted total: UGX {money(folio.contracted_total||null)} · {folio.agreed_rate_schedule?.length} dated nights</p><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Contract night</th><th>Gross</th><th>Net</th><th>Tax</th></tr></thead><tbody>{folio.agreed_rate_schedule?.map(n=><tr key={n.night}><td>{n.night}</td><td>{money(n.gross)}</td><td>{money(n.net)}</td><td>{money(n.tax)}</td></tr>)}</tbody></table></div></>}<p>Posted bank payments: UGX {money(folio.payments)} · Deposits applied: UGX {money(folio.applied)} · Unapplied deposits: UGX {money(folio.unapplied_deposits)}</p><p>Pending deposits: UGX {money(folio.pending_deposits)} · Pending allocations: UGX {money(folio.pending_allocations)} · Pending payments: UGX {money(folio.pending_payments)}</p><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Night</th><th>Gross UGX</th><th>Net UGX</th><th>Tax UGX</th><th>Journal status</th></tr></thead><tbody>{folio.nights.map(n=><tr key={n.id}><td>{n.night}</td><td>{money(n.gross)}</td><td>{money(n.net)}</td><td>{money(n.tax)}</td><td>{n.status}</td></tr>)}</tbody></table></div>
 <Panel title="Charge settlement & checkout">{folio.charges.some(c=>c.billing_routed)&&<p className="hs-notice hs-notice-info">Routed charges must be settled in <button className="hs-button" onClick={()=>app.navTo('front-office-billing-windows','Billing Windows')}>Billing Windows</button>. This folio's original totals and checkout controls remain authoritative.</p>}<p>Choose an individual posted charge. Finance prepares a verified bank receipt or applies a previously posted guest deposit. GM approval and Finance posting are required.</p>
 <div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Charge</th><th>Gross UGX</th><th>Unallocated UGX (incl. pending)</th><th>Journal</th></tr></thead><tbody>{folio.charges.map(c=><tr key={c.id}><td>{c.kind==='night'?'Room night · ': 'POS · '}{c.label}</td><td>{money(c.gross)}</td><td>{money(c.outstanding)}</td><td>{c.status}</td></tr>)}</tbody></table></div>
 {write&&<><label>Outstanding posted charge<select value={target} onChange={e=>setTarget(e.target.value)}><option value="">Select charge</option>{folio.charges.filter(c=>c.status==='posted'&&Number(c.outstanding)>0&&!c.billing_routed).map(c=><option key={c.id} value={c.id}>{c.label} · UGX {money(c.outstanding)}</option>)}</select></label>
 {payable&&<><h3>Verified bank payment</h3><Form action="settle" label="Prepare bank receipt journal" busy={busy} save={save}><input type="hidden" name="folio" value={folio.id}/><input type="hidden" name="target" value={payable.id}/><input type="hidden" name="target_kind" value={payable.kind}/><Field name="amount" label="Amount UGX" type="number" min="0.01" max={payable.outstanding}/><Field name="reference" label="Unique bank transaction reference"/><Field name="bank_account" label="Approved bank cash-equivalent GL code"/><label>Evidence<textarea name="evidence" minLength={12} maxLength={250} required/></label><label><input type="checkbox" name="verified" value="true" required/> Matched bank statement; funds not previously posted</label></Form>
 <h3>Apply guest deposit</h3>{folio.deposits.some(d=>Number(d.available)>0)?<Form action="settle" label="Prepare deposit allocation journal" busy={busy} save={save}><input type="hidden" name="folio" value={folio.id}/><input type="hidden" name="target" value={payable.id}/><input type="hidden" name="target_kind" value={payable.kind}/><label>Posted deposit<select name="deposit" required defaultValue=""><option value="">Select deposit</option>{folio.deposits.filter(d=>Number(d.available)>0).map(d=><option key={d.id} value={d.id}>{d.reference} · UGX {money(d.available)}</option>)}</select></label><Field name="amount" label="Amount UGX" type="number" min="0.01" max={payable.outstanding}/><label>Evidence<textarea name="evidence" minLength={12} maxLength={250} required/></label></Form>:<p>No available posted deposits.</p>}</>}</>}
 <h3>Settlement register</h3><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Reference</th><th>Method</th><th>Amount UGX</th><th>Journal status</th></tr></thead><tbody>{folio.settlements.map(s=><tr key={s.id}><td>{s.reference}</td><td>{s.kind}</td><td>{money(s.amount)}</td><td>{s.status}</td></tr>)}</tbody></table></div>
 <h3>Departure clearance</h3>{folio.checkout_blockers.length?<ul>{folio.checkout_blockers.map(b=><li key={b}>{b}</li>)}</ul>:<p>All financial and room checks are clear for scheduled departure.</p>}
 {frontOffice&&!folio.checkout_blockers.length&&<Form action="checkout" label="Confirm checkout & release room" busy={busy} save={async p=>(await confirmAction('Close this fully settled guest folio and release the room as dirty?'))?save(p):false}><input type="hidden" name="folio" value={folio.id}/><label>Checkout confirmation note<textarea name="note" minLength={8} maxLength={250} required/></label></Form>}
 </Panel></FrontOfficeDialog>}
 {tab==='departures'&&<Panel title="Completed departures"><p>Final internal guest statements. These are not fiscal tax invoices.</p><div className="hs-table-wrap"><table className="hs-table"><thead><tr><th>Guest / Reservation</th><th>Room</th><th>Checked out</th><th>Balance UGX</th><th>Statement</th></tr></thead><tbody>{data.departures.map(d=><tr key={d.id}><td>{d.statement.name}</td><td>{d.room}</td><td>{new Date(d.closed_at).toLocaleString('en-UG')}</td><td>{money(d.statement.posted_balance)}</td><td><button className="hs-button" onClick={()=>printDeparture(d)}>Print statement</button></td></tr>)}</tbody></table>{!data.departures.length&&<p>No completed departures.</p>}</div></Panel>}
 <p className="hs-notice hs-notice-info">Scheduled checkout and verified bank receipts are supported. Early departures, overstays, guest refunds, fiscal invoices, electronic payment initiation and full night audit remain restricted.</p>
 </section>
}
