import assert from 'node:assert/strict'
import {test} from 'node:test'
import {readFileSync} from 'node:fs'
const get=path=>readFileSync(new URL(path,import.meta.url),'utf8')
test('stock variance uses selected count and paginated store/item ledger; register includes author',()=>{
 const ui=get('../enterprise/OperationsAdmin.tsx').split('export function EnterpriseStocktakeVariance()')[1].split('type EngineGroup')[0]
 assert.ok(ui.includes('stock-count-items?stock_count='))
 assert.ok(ui.includes('stock-ledger?item='))
 assert.ok(ui.includes("'&store='"))
 assert.ok(ui.includes("'&page='"))
 assert.ok(ui.includes("label:'List author'"))
 assert.ok(!ui.includes("'stock-ledger']"))
})
test('GRN retains explicit delivery note and distinguishes invoice and actual destinations',()=>{
 const ui=get('../../components/GrnReferenceDocument.tsx')
 for(const marker of ['(invoice ref.)','Supplier Invoice No.','Receiving Store','Direct Department','Requesting Department'])assert.ok(ui.includes(marker))
})
test('stock detail preserves physical quantity and explains allocated quantity without mutation',()=>{
 const ui=get('../../screens/StockOnHand.tsx')
 for(const marker of ['Physical stock on hand','Available for new requests','reserved_allocations','reservation_variance'])assert.ok(ui.includes(marker))
})
test('procurement saves decisions successfully before opening LPO preparation',()=>{
 const ui=get('../../screens/ProcurementWorkbench.tsx')
 assert.ok(ui.includes('Save & prepare LPO'))
 assert.ok(ui.includes('if(saved) onContinueToLpo(id(requisition.id))'))
})
