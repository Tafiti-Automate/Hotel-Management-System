export class ApiHttpError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
    this.name = 'ApiHttpError'
  }
}

export function isUnauthorizedError(error: unknown): boolean {
  return error instanceof ApiHttpError && error.status === 401
}

/** Convert common failed reads into actionable, non-technical guidance. */
export function explainReadFailure(path: string, status: number): string {
  const resource = (path.split('?')[0].replace(/^\/?api\/v1\//, '').split('/').filter(Boolean)[0] || 'records').replace(/-/g, ' ')
  if (status === 401) return 'Your session has expired. Sign in again to continue.'
  if (status === 403) return 'Access restricted: your assigned role cannot view ' + resource +
    '. Ask your manager to review your permissions; never use another employee account.'
  if (status === 404) return 'The requested ' + resource + ' is not available. Refresh or contact support.'
  if (status >= 500) return 'The server could not load ' + resource + '. Your records have not been changed. Retry once the service recovers.'
  if (status === 429) return 'Too many requests. Wait a moment before refreshing.'
  return 'Could not load ' + resource + '. Check your filters and retry.'
}

const INTERNAL_FIELDS = /^(?:traceback|stack|stack_trace|debug|exception|exception_type|sql|query|token|access_token|refresh_token|authorization|secret|credentials|request_id)$/i
const DUPLICATE_CONSTRAINT = /(?:duplicate key value violates unique constraint|unique constraint failed|SQLSTATE\s*23505)/i
const INTERNAL_MESSAGE = /(?:Traceback \(most recent call last\)|(?:django\.db|psycopg|sqlite3)\.|\b(?:IntegrityError|OperationalError|ProgrammingError|SQLSTATE|KeyError|AttributeError|ValueError|TypeError)\b\s*:|<\s*(?:html|!doctype|script|pre)\b|(?:password|authorization|token|secret)\s*=\s*\S+|authorization\s*:\s*(?:bearer|token)\s+\S+|(?:postgres(?:ql)?|mysql):\/\/|\b(?:check|foreign key|not null) constraint failed\b|\bSQLSTATE\b|\bviolates (?:check|foreign key|not-null) constraint\b)/i
const GENERIC_REQUIRED = /^(?:this field (?:is required|may not be null|may not be blank|cannot be null|cannot be blank)|this field is required and cannot be blank)\.?$/i
const fieldLabels: Record<string, string> = {
  branch: 'Branch',
  branch_id: 'Branch',
  hotel: 'Property',
  store: 'Store',
  department: 'Department',
  item: 'Article',
  supplier: 'Supplier',
  unit: 'Unit of measure',
  quantity_received: 'Received quantity',
  quantity_rejected: 'Rejected quantity',
  approved_quantity: 'Approved quantity',
  supplier_invoice_no: 'Supplier invoice number',
  delivery_note_no: 'Delivery note number',
  purchase_order: 'Purchase order (LPO)',
  requisition: 'Requisition',
}

function humanField(field: string): string {
  if (Object.prototype.hasOwnProperty.call(fieldLabels, field)) return fieldLabels[field]
  const label = field.replace(/_/g, ' ').trim()
  return label.charAt(0).toUpperCase() + label.slice(1)
}

function safeText(value: unknown): string {
  if (typeof value !== 'string') return ''
  const message = value.trim()
  if (!message || INTERNAL_MESSAGE.test(message) || message.length > 1500) return ''
  return message
}

/**
 * Render DRF field errors, lists, nested line errors and CSV row errors without
 * exposing raw JSON, internal exception metadata or ambiguous field codes.
 * Preserve business validation detail (amounts, quantities, lock reasons).
 */
export function explainValidation(body: unknown, fallback = ''): string {
  const messages: string[] = []
  const visit = (value: unknown, label = '', field = '', depth = 0) => {
    if (depth > 7) return
    if (typeof value === 'string') {
      if (DUPLICATE_CONSTRAINT.test(value)) {
        messages.push((label ? label + ': ' : '') + 'A matching record already exists. Check the existing record before trying again.')
        return
      }
      const message = safeText(value)
      if (!message) return
      // Older endpoints or callers can return a field-prefixed string rather
      // than the normal nested JSON form. Don't re-expose technical wording.
      const prefixedRequired = !label && /^([a-zA-Z][a-zA-Z0-9_]*):\s*(.+)$/.exec(message)
      if (prefixedRequired && GENERIC_REQUIRED.test(prefixedRequired[2])) {
        visit(prefixedRequired[2], humanField(prefixedRequired[1]), prefixedRequired[1], depth + 1)
        return
      }
      const duplicateFields = /^The fields (.+) must make a unique set\.?$/i.exec(message)
      if (duplicateFields && /^[a-zA-Z0-9_, ]+$/.test(duplicateFields[1])) {
        messages.push('A record with these details already exists (' + duplicateFields[1].split(',').map(value => humanField(value.trim())).join(', ') + '). Open the existing record or change the duplicate values.')
      } else if (label && /^(?:Invalid pk .+object does not exist|.+ is not a valid UUID)\.?$/i.test(message)) {
        messages.push(label + ': select an available record and try again.')
      } else if (GENERIC_REQUIRED.test(message) && /^(?:branch|branch_id)$/.test(field)) {
        messages.push((label || 'Branch') + ': select a branch, or ask your administrator to confirm your branch assignment.')
      } else if (GENERIC_REQUIRED.test(message) && label) {
        messages.push(label + ': enter or select a value.')
      } else {
        messages.push(label ? label + ': ' + message : message)
      }
      return
    }
    if (Array.isArray(value)) {
      value.forEach((item, index) => {
        const rowLabel = item && typeof item === 'object' && !Array.isArray(item)
          ? (label ? label + ' ' : '') + 'line ' + (index + 1)
          : label
        visit(item, rowLabel, field, depth + 1)
      })
      return
    }
    if (!value || typeof value !== 'object') return
    const record = value as Record<string, unknown>
    // The bulk import endpoints return errors: [{row: 2, error: {...}}].
    // Display the actual CSV row, not a serialized object or a guessed index.
    if ((typeof record.row === 'number' || typeof record.row === 'string') &&
        /^\d+$/.test(String(record.row)) && Object.prototype.hasOwnProperty.call(record, 'error')) {
      visit(record.error, 'Row ' + record.row, '', depth + 1)
      return
    }
    for (const [key, detail] of Object.entries(record)) {
      if (INTERNAL_FIELDS.test(key) || (key === 'code' && typeof detail === 'string') || (key !== '__all__' && !/^[a-zA-Z][a-zA-Z0-9_]*$/.test(key))) continue
      if (['detail', 'message', 'non_field_errors', '__all__', 'blockers', 'errors', 'error'].includes(key)) {
        visit(detail, label, field, depth + 1)
      } else {
        const next = label ? label + ' · ' + humanField(key) : humanField(key)
        visit(detail, next, key, depth + 1)
      }
    }
  }
  visit(body)
  const unique = [...new Set(messages)]
  if (!unique.length) return fallback
  // Keep lengthy CSV errors readable without silently claiming they were fixed.
  const visible = unique.slice(0, 12)
  if (unique.length > visible.length) visible.push('Additional issues: ' + (unique.length - visible.length) + '. Review the remaining entries.')
  return visible.join('\n')
}

/** Keep the HTTP status on the exception for session/access logic; simplify only its display text. */
export function explainApiFailure(body: unknown, status: number, fallback: string, options: {
  requestId?: string | null
  mutation?: boolean
} = {}): string {
  const requestId = options.requestId
  const reference = requestId && /^[a-zA-Z0-9_-]{1,120}$/.test(requestId)
    ? ' Support reference: ' + requestId + '.' : ''
  if (status >= 500) {
    // Never display a response body for server failures. A mutation might have
    // committed before the response was lost: don't recommend a blind retry.
    return (options.mutation
      ? 'The server could not confirm this action. Check the original record before retrying.'
      : 'The server is temporarily unavailable. Refresh when the service recovers.') + reference
  }
  if (status === 401) return 'Your session has expired. Sign in again to continue.'
  if (status === 429) return 'Too many requests. Wait a moment before trying again.'
  if (status === 404) return 'The record is unavailable. Refresh the list, or ask your administrator to confirm access.'
  const details = explainValidation(body)
  if (status === 403) {
    const generic = /^(?:you do not have permission to perform this action\.?|permission denied\.?)$/i
    return details && !generic.test(details)
      ? details + ' Ask your manager to review your permissions.'
      : 'Your assigned role cannot perform this action. Ask your manager to review your permissions.'
  }
  if (status === 409) return details || 'This record may have changed or already been processed. Refresh it before continuing.'
  if (status === 423) return details || 'This record is locked and cannot be changed. Contact your manager if a correction is needed.'
  return details || fallback
}
