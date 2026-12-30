import test from 'node:test'
import assert from 'node:assert/strict'
import {auditMoney,managementCsv} from './nightAuditExperience.ts'
import {requiresSharedSnapshot} from './workspaceIsolation.ts'
test('night audit is independently requested; unknown cash is not zero',()=>{
 assert.equal(requiresSharedSnapshot('hotel-night-audit'),false)
 assert.equal(auditMoney(null),'—')
 assert.equal(auditMoney(undefined),'—')
 assert.equal(auditMoney('0.00'),'0.00')
})
test('export distinguishes legacy evidence, escapes spreadsheet formulas and leaves missing counts blank',()=>{
 const report={business_date:'2026-12-29',status:'closed',fingerprint:'hash',blockers:['=1+1'],outlets:[],occupancy:[],arrivals:0,departures:0,inhouse_count:0}
 const csv=managementCsv(report)
 assert.match(csv,/"'=1\+1"/)
 assert.match(csv,/Legacy audit snapshot/)
 assert.match(csv,/"Cash sales","","UGX"/)
 const advanced={revenue_centres:{count:0,shown:0,rows:[]},department_revenue:{count:0,shown:0,rows:[]},outstanding_folios:{count:0,shown:0,rows:[]},stay_exceptions:{count:0,shown:0,rows:[]},pending_journals:{count:0,shown:0,rows:[]},cashier_shifts:{count:1,shown:1,rows:[{id:'shift',outlet:'bar',cashier:'staff',opening_float:'100.00',cash_sales:'0.00',refunds:'0.00',advances:'0.00',expected:'100.00',counted:null,variance:null,status:'open_at_cutoff',note:'@formula'}]},shortage:'0.00',overage:'0.00'}
 const r=managementCsv({...report,advanced})
 assert.match(r,/"Physical count","","UGX"/)
 assert.match(r,/"Variance","","UGX"/)
 assert.match(r,/"'@formula"/)
})
