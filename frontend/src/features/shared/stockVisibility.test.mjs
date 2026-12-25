import {test} from 'node:test'
import assert from 'node:assert/strict'
import {stockPosition,quantityText,quantitySort,recordedValuation,valuationText} from './stockVisibility.ts'
import {batchExpiryRange,batchStatus,batchCsv} from './batchRegister.ts'
import {canAccessRoute} from '../../lib/access.ts'
import {pathForRoute} from '../../lib/navigation.ts'
const balance={quantity_in_stock:'8.0000',quantity_reserved:'1.0000',quantity_quarantined:'0.0000',available_quantity:'7.0000',reorder_level:'2.0000',reservation_variance:'0.0000'}
test('recorded balances distinguish physical, reserved, held and available; preserve unknown',()=>{
 assert.equal(stockPosition(balance).label,'Available')
 assert.equal(stockPosition({...balance,quantity_quarantined:'2',available_quantity:'5'}).label,'Available')
 assert.equal(stockPosition({...balance,quantity_reserved:null}).label,'Stock details incomplete')
 assert.equal(stockPosition({...balance,available_quantity:'8'}).label,'Reconciliation needed')
 assert.equal(stockPosition({...balance,reservation_variance:'-1'}).label,'Reconciliation needed')
 assert.equal(quantityText(null),'Not recorded')
 assert.equal(quantityText('0.0000'),'0')
 assert.equal(quantityText('12',6),'2')
 assert.equal(quantitySort(null,'0',true),1)
})
test('valuation uses exact recorded amounts, never mixes currencies or silently values absent rows at zero',()=>{
 assert.deepEqual(recordedValuation([{total_value:'1000.0001'},{total_value:'2.9999'},{total_value:null},{total_value:'12',currency:'USD'}],'total_value'),{text:'UGX 1,003 • USD 12',missing:1})
 assert.equal(valuationText({unit_amount:'0'},'unit_amount'),'UGX 0')
 assert.equal(valuationText({},'unit_amount'),'Not recorded')
 assert.equal(recordedValuation([{}],'total_value').text,'Not recorded')
})
test('expiry quick filters include exact local calendar boundaries, original base unit and quantity',()=>{
 assert.deepEqual(batchExpiryRange('expired','2027-01-01'),{from:'',to:'2026-12-31'})
 assert.deepEqual(batchExpiryRange('today','2026-12-25'),{from:'2026-12-25',to:'2026-12-25'})
 assert.deepEqual(batchExpiryRange('upcoming','2026-12-25'),{from:'2026-12-26',to:'2027-03-25'})
 assert.equal(batchStatus({expiry_date:'2026-12-24'},'2026-12-25'),'Expired')
 assert.equal(batchStatus({expiry_date:'2026-12-25'},'2026-12-25'),'Expires today')
 assert.equal(batchStatus({expiry_date:'2027-01-01'},'2026-12-25'),'Expiring')
 assert.equal(batchStatus({expiry_date:'2026-02-30'},'2026-12-25'),'Expiry unavailable')
 assert.match(batchCsv([{batch_number:'A',quantity:'20',remaining_quantity:'8',base_unit_name:'kg'}]),/"kg","20","8"/)
})
test('batch route requires scoped operational role and explicit read permission',()=>{
 const user={role:'Store Keeper',employeeId:'employee',branchId:'branch',permissions:['inventory.view_inventorybatch'],isSuperuser:false}
 assert.equal(canAccessRoute(user,'batches'),true)
 assert.equal(canAccessRoute({...user,role:'Cost Controller'},'batches'),true)
 for(const wrong of [{role:'System Administrator'},{role:'Department Supervisor'},{isSuperuser:true},{permissions:[]},{branchId:''},{employeeId:''}])
   assert.equal(canAccessRoute({...user,...wrong},'batches'),false)
 assert.equal(pathForRoute('batches'),'/inventory/batches')
})
