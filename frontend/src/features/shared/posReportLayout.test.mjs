import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const read=p=>readFileSync(new URL(p,import.meta.url),'utf8')
test('POS catalogue has its own responsive tracks and a complete row structure',()=>{
 const screen=read('../../screens/POSReportCentre.tsx')
 const css=read('../../pos-report-centre.css')
 assert.ok(screen.includes('className="posrc-report-row"'))
 assert.ok(screen.includes('className="posrc-row-icon"'))
 assert.ok(screen.includes('className="posrc-row-copy"'))
 assert.ok(screen.includes('className="posrc-open"'))
 assert.ok(!screen.includes('className="tafiti-report-link"'))
 assert.ok(css.includes('grid-template-columns:28px minmax(0,1fr) max-content'))
 assert.ok(css.includes('white-space:normal!important'))
 assert.ok(css.includes('text-overflow:clip!important'))
 assert.ok(read('../../../app/layout.tsx').includes("import '../src/pos-report-centre.css'"))
})
test('opened report replaces catalogue and provides a back action',()=>{
 const screen=read('../../screens/POSReportCentre.tsx')
 assert.ok(screen.includes('!meta&&!loading&&<div className="posrc-groups"'))
 assert.ok(screen.includes('All POS reports'))
 assert.ok(screen.includes('aria-label="POS report categories"'))
 assert.ok(!screen.includes('workflow gaps'))
})
