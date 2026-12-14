import assert from 'node:assert/strict'
import {test} from 'node:test'
import {readFileSync} from 'node:fs'
import {virtualRange,VIRTUAL_ROW_HEIGHT,parseAuditPage} from './virtualRange.ts'
test('virtual geometry stays bounded across 50,000 synthetic rows',()=>{
 const count=50000
 for(const offset of [0,440,500000,2199900,2201000]){
  const r=virtualRange(count,offset,520)
  assert.ok(r.start>=0&&r.end<=count&&r.end>=r.start)
  assert.ok(r.end-r.start<=25)
  assert.equal(r.top+(r.end-r.start)*VIRTUAL_ROW_HEIGHT+r.bottom,count*VIRTUAL_ROW_HEIGHT)
 }
 assert.deepEqual(virtualRange(0,500,440),{start:0,end:0,top:0,bottom:0})
})
test('audit pages require server count and valid navigation metadata',()=>{
 assert.deepEqual(parseAuditPage({count:100,results:[{id:'a'}],next:'next',previous:null}),{count:100,results:[{id:'a'}],hasNext:true,hasPrevious:false})
 for(const input of [[],{count:-1,results:[],next:null,previous:null},{count:1,results:[1,2],next:null,previous:null},{count:26,results:Array(26).fill({}),next:null,previous:null}])assert.throws(()=>parseAuditPage(input))
})
test('virtual rendering remains opt-in and cannot apply to transaction selection',()=>{
 const t=readFileSync(new URL('../../components/EnterpriseTable.tsx',import.meta.url),'utf8')
 assert.match(t,/allowVirtual&&!onSelectionChange&&virtualEnabled/)
 assert.match(t,/pageRows.slice\(range.start,range.end\)/)
 assert.match(t,/aria-hidden="true" className="axis-virtual-spacer"/)
 const audit=readFileSync(new URL('../../screens/AuditLog.tsx',import.meta.url),'utf8')
 assert.match(audit,/readBackendPayload<unknown>/)
 assert.doesNotMatch(audit,/readBackendRecords/)
})
