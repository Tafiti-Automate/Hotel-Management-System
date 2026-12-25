import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {normalCount,countedValue,stocktakeCoverage,monthLineComplete,monthLineChanged,monthLineNeedsNote,stocktakeEntryStep} from './stocktakeWorkflow.ts'

test('blank count is missing, explicit zero is counted, and formatting alone is not a dirty edit',()=>{
 const lines=[{id:'a',physical_quantity:null},{id:'b',physical_quantity:'0.0000'},{id:'c',physical_quantity:'4.2000'}]
 assert.deepEqual(stocktakeCoverage(lines,{a:'0',b:'0',c:'4.2'}),{total:3,recorded:2,remaining:1,dirty:1,invalid:0})
 assert.deepEqual(stocktakeCoverage(lines,{a:'',b:'',c:'4.2'}),{total:3,recorded:2,remaining:1,dirty:1,invalid:1})
 assert.equal(countedValue('0'),true)
 for(const value of [null,'','1e3','2.12345','-1','10000000000'])assert.equal(countedValue(value),false)
 assert.equal(normalCount('0004.2000'),'4.2')
 const saved=stocktakeCoverage(lines.map(l=>({...l,physical_quantity:'0.0000'})),{a:'0',b:'0.0',c:'0.00'})
 assert.equal(saved.recorded,3);assert.equal(saved.dirty,0);assert.equal(stocktakeEntryStep('in_progress',saved).stage,'Ready to submit')
})

test('month-end requires every known batch and counts changes by numeric text, not formatting',()=>{
 const line={id:'a',physical_quantity:'4.0000',system_quantity:'4.0000',batches:[{id:'b',physical_quantity:'0.0000',system_quantity:'0.0000'},{id:'c',physical_quantity:'4.0000',system_quantity:'4.0000'}]}
 assert.equal(monthLineComplete(line,{a:'4'},{b:'0',c:'4.0000'}),true)
 assert.equal(monthLineComplete(line,{a:'4'},{b:'',c:'4'}),false)
 assert.equal(monthLineComplete(line,{a:'4'},{b:'0',c:'4.12345'}),false)
 assert.equal(monthLineChanged(line,{a:'4'},{b:'0',c:'4'}),false)
 assert.equal(monthLineChanged(line,{a:'4'},{b:'1',c:'3'}),true)
 assert.equal(monthLineNeedsNote(line),false)
 assert.equal(monthLineNeedsNote({...line,batches:[{id:'b',physical_quantity:'1',system_quantity:'0'},{id:'c',physical_quantity:'3',system_quantity:'4'}]}),true)
 assert.equal(monthLineNeedsNote({id:'x',physical_quantity:null,system_quantity:'4'}),false)
})
test('approval and posting statuses distinguish recorded count from live balance',()=>{
 const coverage={total:1,recorded:1,remaining:0,dirty:0,invalid:0}
 assert.match(stocktakeEntryStep('submitted',coverage).next,/independent Financial Manager/)
 assert.match(stocktakeEntryStep('approved',coverage).stage,/not posted/)
 assert.match(stocktakeEntryStep('applied',coverage).stage,/locked/)
})
test('existing inventory route guards actual submit and recovery, preserves blind values and exposes server blockers',()=>{
 const regular=readFileSync(new URL('../../screens/StoreInventory.tsx',import.meta.url),'utf8')
 const monthly=readFileSync(new URL('../../screens/MonthEndStocktake.tsx',import.meta.url),'utf8')
 assert.match(regular,/const controller = app\.user\.role\.trim\(\)\.toLowerCase\(\) === 'cost controller'/)
 assert.match(regular,/disabled=\{busy\|\|coverage\.dirty>0\|\|coverage\.remaining>0/)
 assert.match(regular,/action==='submit'&&\(!editable\|\|!coverage\.total\|\|coverage\.remaining/)
 assert.match(regular,/const canShowTheoretical = \['submitted','approved','applied'\]/)
 assert.match(regular,/countedValue\(line\.physical_quantity\).*recordedNumber\(line\.variance\)/)
 assert.doesNotMatch(regular,/number\(line\.physical_quantity\) - number\(line\.system_quantity\)/)
 assert.match(monthly,/operation==='submit'&&\(recoverable\|\|dirty/)
 assert.match(monthly,/rowUnsavedIncomplete>0 \|\| !row\.lines\.some/)
 assert.match(monthly,/approvalBlockers>0/)
 assert.match(monthly,/reconciliation\.data\.blockers/)
 assert.match(monthly,/v===''\|\|countedValue\(v\)/)
})
