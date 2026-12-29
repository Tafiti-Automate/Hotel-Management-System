// Presentation only. Do not infer approvals, balances, or audit events.
export type DetailRecord = Record<string, unknown>
const hidden = new Set(['api_id','apiid','photo','photo_url','photourl','audit_timeline_unavailable'])
export const isRecord = (value:unknown):value is DetailRecord => Boolean(value)&&typeof value==='object'&&!Array.isArray(value)
export const normalizedKey = (key:string) => key.replace(/([a-z0-9])([A-Z])/g,'$1_$2').toLowerCase()
export function visibleDetailKey(key:string) {
 const normalized=normalizedKey(key)
 // Defense in depth: credentials are not business record details.
 return !hidden.has(normalized)&&!/(^|_)(password|passcode|secret|token|credential|credentials|api_key|private_key|authorization|session_key|one_time_code|otp)(_|$)/.test(normalized)
}
export function humaniseDetail(key:string) {
 if(normalizedKey(key)==='id')return 'Record ID'
 return key.replace(/([a-z0-9])([A-Z])/g,'$1 $2').replace(/_/g,' ').replace(/\b\w/g,letter=>letter.toUpperCase()).replace(/\b(Id|Vat|Tin|Nin|Sku|Grn|Lpo|Soh|Ugx)\b/g,value=>value.toUpperCase())
}
export function formatDetail(value:unknown,key='') {
 if(value===null||value===undefined||value==='')return '—'
 if(typeof value==='boolean')return value?'Yes':'No'
 if(typeof value==='number')return Number.isFinite(value)?value.toLocaleString('en-UG',{maximumFractionDigits:20}):'—'
 if(Array.isArray(value))return value.length+' records'
 if(isRecord(value))return 'Record'
 const text=String(value)
 if(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(text)){
  const date=new Date(text)
  if(!Number.isNaN(date.getTime()))return new Intl.DateTimeFormat('en-UG',{dateStyle:'medium',timeStyle:'short'}).format(date)
 }
 if(/(^|_)(amount|price|total|subtotal|balance|cost|rate)(_|$)/.test(normalizedKey(key))&&/^-?\d+(?:\.\d+)?$/.test(text)){
  const [whole,fraction]=text.split('.')
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(fraction===undefined?'':'.'+fraction)
 }
 // Identifiers, references, emails and codes must retain exact spelling.
 return text
}
const eventKey = (key:string)=>/^audit_timeline$/.test(normalizedKey(key))
const timestampNames:Record<string,string>={
 created_at:'Created',updated_at:'Updated',submitted_at:'Submitted',approved_at:'Approved',
 rejected_at:'Rejected',posted_at:'Posted',received_at:'Received',issued_at:'Issued',
 closed_at:'Closed',cancelled_at:'Cancelled',checked_in_at:'Checked in',checked_out_at:'Checked out',
}
export function describeRecord(record:DetailRecord,preferredKeys:readonly string[]=[]) {
 const keys=[...new Set([...preferredKeys.filter(key=>Object.prototype.hasOwnProperty.call(record,key)),...Object.keys(record)])].filter(visibleDetailKey)
 const simple=keys.filter(key=>!Array.isArray(record[key])&&!isRecord(record[key]))
 // Keep the technical identifier available without making it the first thing staff see.
 if(simple.includes('id')&&!preferredKeys.includes('id')){simple.splice(simple.indexOf('id'),1);simple.push('id')}
 const related=keys.filter(key=>!eventKey(key)&&(Array.isArray(record[key])||isRecord(record[key])))
 const timelineKey=keys.find(eventKey)
 const audit=timelineKey&&Array.isArray(record[timelineKey])?(record[timelineKey] as unknown[]).filter(isRecord):[]
 const timeline=audit.map((event,index)=>({
  key:'audit-'+index,
  title:typeof event.action==='string'?humaniseDetail(event.action):'Recorded event',
  timestamp:typeof event.created_at==='string'?event.created_at:'',
  actor:typeof event.actor==='string'?event.actor:'',
  evidence:typeof event.entry_hash==='string'?event.entry_hash:'',
  sequence:typeof event.sequence==='number'?event.sequence:null,
 }))
 // Dates are recorded fields, not a fabricated audit trail.
 const recordedDates=simple.filter(key=>timestampNames[normalizedKey(key)]&&typeof record[key]==='string'&&
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(String(record[key]))&&Number.isFinite(Date.parse(String(record[key]))))
  .map(key=>({key,title:timestampNames[normalizedKey(key)],timestamp:String(record[key])}))
  .sort((a,b)=>Date.parse(b.timestamp)-Date.parse(a.timestamp))
 const referenceKeys=['reference','reference_number','reference_no','document_number','requisition_no','requisition_number','po_number','order_number','lpo_number','grn_number','invoice_number','transfer_number','batch_number','employee_code','sku','code','number']
 const reference=referenceKeys.map(candidate=>keys.find(key=>normalizedKey(key)===candidate)).filter((key):key is string=>!!key)
  .map(key=>record[key]).find(value=>typeof value==='string'&&value.trim()||typeof value==='number')
 return {simple,related,timeline,hasAudit:!!timelineKey,recordedDates,reference:reference===undefined?'':String(reference)}
}
