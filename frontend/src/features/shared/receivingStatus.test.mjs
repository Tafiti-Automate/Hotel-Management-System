import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { receivingOrderLabel, receivingReceiptLabel, receivingReceiptExplanation, requiresStoresPosting } from './receivingStatus.ts'

test('posted receipts and legacy awaiting-posting receipts are clearly distinct', () => {
  assert.equal(receivingReceiptLabel('posted'), 'Stock on Hand updated')
  assert.match(receivingReceiptExplanation('posted'), /already in Stock on Hand.*no second posting is required/)
  assert.equal(requiresStoresPosting('posted'), false)
  for (const status of ['received', 'inspected']) {
    assert.match(receivingReceiptLabel(status), /awaiting Stores/)
    assert.match(receivingReceiptExplanation(status), /awaiting Stores verification/)
    assert.equal(requiresStoresPosting(status), true)
  }
  assert.equal(receivingReceiptLabel('cancelled'), 'Cancelled')
  assert.equal(requiresStoresPosting('cancelled'), false)
  assert.equal(requiresStoresPosting('draft'), false)
  assert.equal(receivingOrderLabel('partially_received'), 'Partly delivered')
  assert.equal(receivingOrderLabel('issued'), 'Ready to receive')
})

test('receiving workspace preserves blind count and describes the real automatic-posting behavior', () => {
  const view = readFileSync(new URL('../../screens/ReceivingClerkWorkspaceV2.tsx', import.meta.url), 'utf8')
  assert.match(view, /Accepted quantities are posted to Stock on Hand automatically/)
  assert.match(view, /receivingReceiptExplanation\(receipt.status\)/)
  assert.match(view, /requiresStoresPosting\(row.status\)/)
  assert.match(view, /grns.filter\(\(row\) => id\(row.status\) === 'posted'\).length/)
  assert.match(view, /Save & lock blind count/)
  assert.doesNotMatch(view, /Stores independently verifies this GRN before posting accepted stock/)
})
