import test from 'node:test'
import assert from 'node:assert/strict'
import { emptyWasteForm, loadWasteOperation, saveWasteOperation } from './wasteSubmission.ts'

test('ambiguous waste submission retains operation UUID and payload across reloads, scoped by account and property', () => {
  const rows = new Map()
  const storage = {
    getItem: key => rows.get(key) ?? null,
    setItem: (key, value) => rows.set(key, value),
    removeItem: key => rows.delete(key),
  }
  const key = 'axis:waste:pending:tenant/employee/property'
  const pending = {requestId: '123e4567-e89b-42d3-a456-426614174000', form: {...emptyWasteForm(), quantity: '2.0000', note: 'Spoiled after preparation'}}
  saveWasteOperation(key, pending, storage)
  assert.deepEqual(loadWasteOperation(key, storage), pending)
  assert.equal(loadWasteOperation(key + '-another-property', storage), null)
  saveWasteOperation(key, null, storage)
  assert.equal(loadWasteOperation(key, storage), null)
  rows.set(key, '{"requestId":"bad","form":{}}')
  assert.equal(loadWasteOperation(key, storage), null)
})
