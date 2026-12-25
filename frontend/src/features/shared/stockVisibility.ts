/** Read-only presentation of recorded stock evidence. No derived operational balances. */
import {recordedNumber, stockSignal, type Signal} from '../../lib/operationalSignals'

type Balance = Record<string, unknown>
const number = (value: unknown): number | null => {
  if (typeof value !== 'number' && typeof value !== 'string') return null
  if (!/^-?\d+(?:\.\d+)?$/.test(String(value).trim())) return null
  const n = recordedNumber(value)
  return n === null || n < 0 ? null : n
}
export const stockNumber = number

export function quantityText(value: unknown, factor = 1): string {
  const amount = number(value)
  if (amount === null || !Number.isFinite(factor) || factor <= 0) return 'Not recorded'
  return (amount / factor).toLocaleString('en-UG', {maximumFractionDigits: 4})
}
export function quantitySort(a: unknown, b: unknown, descending = false): number {
  const left = number(a), right = number(b)
  if (left === null) return right === null ? 0 : 1
  if (right === null) return -1
  return descending ? right - left : left - right
}
export function stockPosition(row: Balance): Signal {
  const physical = number(row.quantity_in_stock), reserved = number(row.quantity_reserved),
    quarantined = number(row.quantity_quarantined), available = number(row.available_quantity)
  if ([physical, reserved, quarantined, available].some(value => value === null))
    return {label:'Stock details incomplete', tone:'attention'}
  const variance = recordedNumber(row.reservation_variance)
  if (reserved! + quarantined! > physical! + 0.00005 ||
      Math.abs(available! - Math.max(physical! - reserved! - quarantined!, 0)) > 0.00005 ||
      (variance !== null && Math.abs(variance) > 0.00005))
    return {label:'Reconciliation needed', tone:'attention'}
  const signal = stockSignal(available, physical, row.reorder_level)
  if (signal.label === 'Available' && number(row.reorder_level) === null)
    return {label:'Reorder level not recorded', tone:'attention'}
  return signal
}

const scale = BigInt(10000)
function decimalUnits(value: unknown): bigint | null {
  // The balance serializer supplies decimal amounts (four places) in the
  // system's accounting currency. Preserve exact digits in totals.
  if (typeof value !== 'number' && typeof value !== 'string') return null
  const match = /^(\d+)(?:\.(\d{1,4}))?$/.exec(String(value).trim())
  if (!match) return null
  return BigInt(match[1]) * scale + BigInt((match[2] || '').padEnd(4,'0'))
}
function fixedText(units: bigint): string {
  const whole = (units / scale).toLocaleString('en-UG')
  const fraction = (units % scale).toString().padStart(4,'0').replace(/0+$/,'')
  return whole + (fraction ? '.' + fraction : '')
}
// The ERP stores accounting valuation in UGX. Keep explicit currencies
// separate should the backend supply them; never add unlike currencies.
const currency = (row: Balance): string | null => {
  if (row.currency == null || row.currency === '') return 'UGX'
  const code = String(row.currency).trim().toUpperCase()
  return /^[A-Z]{3}$/.test(code) ? code : null
}
export function valuationText(row: Balance, field: string, factor = 1): string {
  const units = decimalUnits(row[field]), code = currency(row)
  if (units === null || code === null || !Number.isFinite(factor) || factor <= 0) return 'Not recorded'
  if(factor === 1) return code + ' ' + fixedText(units)
  // Alternate-unit costs are display conversions only; actual stock value
  // remains the recorded base-unit valuation.
  const converted = Number(units) / Number(scale) * factor
  return Number.isFinite(converted) ? code + ' ' + converted.toLocaleString('en-UG', {maximumFractionDigits:4}) : 'Not recorded'
}
export function recordedValuation(rows: Balance[], field: string): {text: string; missing: number} {
  const amounts = new Map<string,bigint>()
  let missing = 0
  for (const row of rows) {
    const units = decimalUnits(row[field]), code = currency(row)
    if (units === null || code === null) { missing++; continue }
    amounts.set(code,(amounts.get(code) || BigInt(0)) + units)
  }
  return {text: amounts.size
    ? [...amounts].sort(([a],[b])=>a.localeCompare(b)).map(([code,units])=>code+' '+fixedText(units)).join(' • ')
    : rows.length ? 'Not recorded' : 'No records',missing}
}
