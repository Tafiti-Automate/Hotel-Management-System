import test from 'node:test'
import assert from 'node:assert/strict'
import { canViewReport } from '../../lib/access.ts'
import { isOperationalReport } from '../../lib/api.ts'
import { buildOperationalReport } from '../../lib/reports.ts'
import { reports } from '../../lib/data.ts'

const user = role => ({role,isSuperuser:false,permissions:[]})
const ids=['consumptionVariance','stockLossExceptions','menuCostIntelligence','supplierDeliveryPerformance','supplierOrderPriceTrend']
test('intelligence reports appear in the operational catalogue and respect role entitlement',()=>{
 for(const id of ids){
  assert.ok(reports.some(r=>r.id===id&&r.source==='backend'))
  assert.equal(isOperationalReport(id),true)
  for(const role of ['Cost Controller','Financial Manager','General Manager']) assert.equal(canViewReport(user(role),id),true)
  for(const role of ['Cashier','Store Keeper','Receptionist']) assert.equal(canViewReport(user(role),id),false)
 }
 assert.equal(canViewReport(user('Procurement Manager'),'supplierDeliveryPerformance'),true)
 assert.equal(canViewReport(user('Procurement Manager'),'menuCostIntelligence'),false)
})
test('missing usage is represented as unknown, shortages have visual alerts and quantities never total across mixed units',()=>{
 const report=buildOperationalReport('consumptionVariance',{title:'Actual vs Theoretical Consumption',subtitle:'Window',notice:'Physical anchors required',columns:[{key:'article',label:'Article',kind:'text'},{key:'actual_consumption',label:'Actual',kind:'text'},{key:'exception',label:'Exception',kind:'text'},{key:'evidence_status',label:'Evidence',kind:'text'}],results:[{article:'Rice',actual_consumption:null,exception:'Review shortage',evidence_status:'Opening physical count unavailable'}]})
 assert.equal(report.rows[0].cells[1].text,'—')
 assert.equal(report.rows[0].cells[2].expiryTone,'signal:danger')
 assert.equal(report.rows[0].cells[3].expiryTone,'signal:attention')
 assert.equal(report.hasTotals,false)
 assert.equal(report.emptyDetail,'Physical anchors required')
})
