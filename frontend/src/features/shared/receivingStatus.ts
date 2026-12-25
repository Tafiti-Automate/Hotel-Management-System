/** Labels describe what happened without changing the backend state. */
export function receivingReceiptLabel(value: unknown): string {
  switch (String(value ?? '')) {
    case 'draft': return 'Draft — not received'
    case 'received': return 'Received — awaiting Stores'
    case 'inspected': return 'Inspected — awaiting Stores'
    case 'posted': return 'Stock on Hand updated'
    case 'cancelled': return 'Cancelled'
    default: return 'Status unavailable'
  }
}

export function requiresStoresPosting(value: unknown): boolean {
  return value === 'received' || value === 'inspected'
}

export function receivingReceiptExplanation(value: unknown): string {
  if (value === 'posted') return 'Accepted quantities are already in Stock on Hand. Review any recorded differences; no second posting is required.'
  if (requiresStoresPosting(value)) return 'This receipt is awaiting Stores verification before accepted stock is posted.'
  if (value === 'cancelled') return 'This receipt was cancelled. It cannot be posted again.'
  if (value === 'draft') return 'This receipt has not yet been confirmed.'
  return 'Refresh to confirm the status of this receipt.'
}

export function receivingOrderLabel(value: unknown): string {
  switch (String(value ?? '')) {
    case 'issued': return 'Ready to receive'
    case 'partially_received': return 'Partly delivered'
    case 'received': return 'Received'
    case 'cancelled': return 'Cancelled'
    default: return 'Status unavailable'
  }
}
