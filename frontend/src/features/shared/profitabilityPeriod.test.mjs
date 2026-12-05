import test from 'node:test'
import assert from 'node:assert/strict'
import { isProfitabilityReport, profitabilityPeriod, reportingToday } from './profitabilityPeriod.ts'

test('profitability uses MTD and YTD from a single report end date', () => {
  assert.deepEqual(profitabilityPeriod('2026-12-05','2026-12-05'),{start:'2026-12-01',end:'2026-12-05',ytdStart:'2026-01-01'})
  assert.deepEqual(profitabilityPeriod('2024-02-29','2026-12-05'),{start:'2024-02-01',end:'2024-02-29',ytdStart:'2024-01-01'})
  for (const end of ['', '2026-12-31','2026-02-30','1900-12-31','2026-1-01']) assert.equal(profitabilityPeriod(end,'2026-12-05'),null)
  assert.equal(isProfitabilityReport('hotel_profitability'),true)
  assert.equal(isProfitabilityReport('hotel_department_profitability'),true)
  assert.equal(isProfitabilityReport('profit_and_loss'),false)
})
test('reporting day follows Kampala midnight rather than UTC midnight', () => {
  assert.equal(reportingToday(new Date('2026-12-04T21:10:00Z')),'2026-12-05')
})
