import test from 'node:test'
import assert from 'node:assert/strict'
import {selectedRecords,pageRange} from './tableUX.ts'
test('transaction selection follows stable IDs rather than row indexes after refresh or sort',()=>{
 const chosen={a:true,b:false,'0':true,deleted:true}
 assert.deepEqual(selectedRecords([{id:'b'},{},{id:'a'},{id:'new'}],chosen),[{id:'a'}])
 assert.deepEqual(selectedRecords([{id:'new'},{}],chosen),[])
})
test('record range stays accurate for filtered, empty and shortened pages',()=>{
 assert.deepEqual(pageRange(28,1,25),{first:26,last:28})
 assert.deepEqual(pageRange(2,7,25),{first:1,last:2})
 assert.deepEqual(pageRange(0,0,25),{first:0,last:0})
})
