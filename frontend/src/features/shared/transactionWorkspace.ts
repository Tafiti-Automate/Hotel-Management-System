/** Display-only utilities. They do not calculate ledger totals, modify source
 * records, or change which transactions are authorized. */
export function registerPage<T>(records:T[],requested:number,pageSize:number){
 const size=Math.max(1,Math.floor(pageSize))
 const pages=Math.max(1,Math.ceil(records.length/size))
 const page=Math.min(pages,Math.max(1,Math.floor(requested)||1))
 const start=(page-1)*size
 return {page,pages,total:records.length,from:records.length?start+1:0,to:Math.min(start+size,records.length),rows:records.slice(start,start+size)}
}
export function matchesRegister(query:string,values:unknown[]){
 const term=query.trim().toLowerCase()
 return !term||values.some(v=>String(v??'').toLowerCase().includes(term))
}
export function groupByReference<T extends Record<string,unknown>>(rows:T[],field:string){
 const index=new Map<string,T[]>()
 for(const row of rows){const key=String(row[field]??'');if(!key)continue;const values=index.get(key);if(values)values.push(row);else index.set(key,[row])}
 return index
}
const amountFields=new Set(['amount','debit','credit','balance','opening_balance','closing_balance','total_debit','total_credit','gross','net','tax','gross_cost','net_book_value','accumulated_depreciation','current_depreciation','depreciation_brought_forward','ledger_balance','source_balance','difference','variance','revenue','expenses','contribution','budget_contribution','linked_payroll','paid_amount','balance_due','outstanding','tracked_balance','original_amount','amount_paid','total_amount'])
export function isFinancialAmountColumn(key:string){return amountFields.has(key)}
export function formatFinancialAmount(value:unknown):string{
 if(value===null||value===undefined||value===''||typeof value==='boolean')return '—'
 const raw=String(value).trim()
 if(!raw)return '—'
 // Format decimal strings without losing cents from large ledger values.
 const m=/^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(raw)
 if(!m)return raw
 const integer=m[2].replace(/^0+(?=\d)/,'').replace(/\B(?=(\d{3})+(?!\d))/g,',')
 return m[1]+integer+'.'+(m[3]||'').padEnd(2,'0')
}
