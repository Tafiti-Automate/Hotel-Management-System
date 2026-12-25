import { test } from 'node:test'
import assert from 'node:assert/strict'
import { toBackendPayload } from '../../lib/api.ts'

test('ordinary UOM save cannot reactivate an inactive unit', () => {
  const data = { uoms: [{ id: 'unit-id', name: 'Piece', abbr: 'pc', status: 'Inactive' }] }
  assert.deepEqual(toBackendPayload('uoms', { name: 'Piece revised', abbr: 'pc' }, data),
    { name: 'Piece revised', abbreviation: 'pc' })
})

test('ordinary Article form omits hidden status while preserving VAT and base unit', () => {
  const data = {
    categories: [{ id: 'group-id', name: 'Soft Drinks', parentId: 'root-id' }],
    uoms: [{ id: 'unit-id', name: 'Piece', abbr: 'pc' }],
  }
  const values = { name: 'Juice', category: 'Soft Drinks', uom: 'Piece', reorder: 5, taxTreatment: 'VAT applicable (18%)', businessType: 'Resale / Revenue Item', status: 'Inactive' }
  assert.deepEqual(toBackendPayload('items', values, data), {
    category: 'group-id', name: 'Juice', unit: 'Piece', base_unit: 'unit-id',
    reorder_level: 5, vat_applicable: true, batch_tracking: false, expiry_tracking: false,
    requires_delivery_temperature: false, business_type: 'resale_revenue',
  })
})
