import { parsePhoneNumberFromString } from 'libphonenumber-js/max'
import { normalizeUgandaPhone } from './ugandaPhone'

export const CONTACT_PHONE_HINT = 'Enter a valid Uganda phone number (0701234567) or an international number with its country code (+44…).'
export const CONTACT_EMAIL_HINT = 'Enter a valid email address such as name@example.com.'

/** Canonical E.164, with Uganda as the default only for unprefixed local numbers. */
export function normalizeContactPhone(value: unknown, required = false): string {
  const raw = String(value ?? '').trim()
  if (!raw) {
    if (required) throw new Error(CONTACT_PHONE_HINT)
    return ''
  }
  let compact = raw.replace(/[\s\-().]/g, '')
  if (!/^\+?[0-9]+$/.test(compact)) throw new Error(CONTACT_PHONE_HINT)
  if (compact.startsWith('00')) compact = '+' + compact.slice(2)
  if (!compact.startsWith('+') || compact.startsWith('+256')) {
    try { return normalizeUgandaPhone(compact, true) }
    catch { throw new Error(CONTACT_PHONE_HINT) }
  }
  const parsed = parsePhoneNumberFromString(compact)
  if (!parsed?.isValid()) throw new Error(CONTACT_PHONE_HINT)
  return parsed.number
}

export function normalizeContactEmail(value: unknown, required = false): string {
  const email = String(value ?? '').trim()
  if (!email) {
    if (required) throw new Error(CONTACT_EMAIL_HINT)
    return ''
  }
  const at = email.lastIndexOf('@'), local = email.slice(0, at), domain = email.slice(at + 1)
  if (email.length > 254 || at < 1 || local.length > 64 || !/^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+$/.test(local) ||
    local.startsWith('.') || local.endsWith('.') || local.includes('..') ||
    !domain.includes('.') || !domain.split('.').every(label => /^[\p{L}\p{N}](?:[\p{L}\p{N}-]{0,61}[\p{L}\p{N}])?$/u.test(label))) {
    throw new Error(CONTACT_EMAIL_HINT)
  }
  return email
}

export function normalizeMomoPhone(value: unknown): string {
  try {
    const normalized = normalizeUgandaPhone(value, true)
    if (/^\+2567[0-9]{8}$/.test(normalized)) return normalized
  } catch { /* use provider-specific message below */ }
  throw new Error('Enter a valid Uganda mobile number such as 0701234567.')
}
