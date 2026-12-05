import { test } from 'node:test'
import assert from 'node:assert/strict'
import { printStyles } from '../../lib/posPrint.ts'
test('thermal formats use conservative printable widths and A4 fallback',()=>{
  assert.match(printStyles('58mm'),/width:50mm/)
  assert.match(printStyles('80mm'),/width:72mm/)
  assert.match(printStyles('A4'),/size:A4/)
  assert.match(printStyles('invalid'),/width:190mm/)
  assert.ok(!printStyles('</style>').includes('</style>'))
})
