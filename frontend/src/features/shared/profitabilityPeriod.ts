// Profitability is month-to-date plus calendar-year-to-date, not an arbitrary date range.
export const isProfitabilityReport = (section: string) =>
  section === 'hotel_profitability' || section === 'hotel_department_profitability'

export function reportingToday(now = new Date(), timeZone = 'Africa/Kampala'): string {
  const parts = new Intl.DateTimeFormat('en-CA', {timeZone, year:'numeric', month:'2-digit', day:'2-digit'}).formatToParts(now)
  const get = (type: string) => parts.find(p => p.type === type)?.value || ''
  return `${get('year')}-${get('month')}-${get('day')}`
}

export function profitabilityPeriod(end: string, today = reportingToday()): {start: string; end: string; ytdStart: string} | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(end) || end < '1901-01-01' || end > today) return null
  const parsed = new Date(end + 'T00:00:00Z')
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0,10) !== end) return null
  return {start: end.slice(0,8)+'01', end, ytdStart:end.slice(0,4)+'-01-01'}
}
