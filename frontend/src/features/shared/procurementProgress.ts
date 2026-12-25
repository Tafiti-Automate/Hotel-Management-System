type ProgressRow = Record<string, unknown>
export type ProgressKind = 'store' | 'requisition' | 'order'
export type ProgressState = 'done' | 'current' | 'waiting' | 'skipped' | 'stopped'
export type ProgressStep = { label: string; state: ProgressState }
export type Progress = { steps: ProgressStep[]; message: string }

const labels = ['Request', 'Approval', 'Purchase', 'Delivery', 'Completed']
const text = (value: unknown) => value == null ? '' : String(value).trim().toLowerCase()
const result = (current: number, message: string, options: { stopped?: boolean; skipPurchase?: boolean; purchaseUnconfirmed?: boolean; complete?: boolean } = {}): Progress => ({
  steps: labels.map((label, index) => ({
    label,
    state: options.skipPurchase && index === 2 ? 'skipped'
      : options.purchaseUnconfirmed && index === 2 ? 'waiting'
      : options.complete || index < current ? 'done'
      : index === current ? options.stopped ? 'stopped' : 'current'
      : 'waiting',
  })),
  message,
})

/** Track the persisted document stage, not the screen the operator is browsing.
 *  A fully received LPO is not conclusive evidence of posted inventory or of
 *  completion of every line in a (potentially multi-supplier) requisition.
 */
export function procurementProgress(kind: ProgressKind, row: ProgressRow, requisitions: ProgressRow[] = []): Progress {
  const status = text(row.status)
  if (kind === 'store') {
    const hasPurchase = Boolean(row.procurement_requisition)
    if (status === 'draft') return result(0, 'Draft: add items and submit the request.')
    if (status === 'rejected') return result(1, 'Request rejected. Review the recorded reason.', { stopped: true })
    if (status === 'cancelled') return result(0, 'Request cancelled. No further action is expected.', { stopped: true })
    if (status === 'pending_department_approval') return result(1, 'Waiting for department approval.')
    if (status === 'submitted') return result(1, 'Waiting for Cost Control or Stores to review the requested quantities.')
    if (status === 'awaiting_procurement') return result(2, 'Stores has requested a purchase for the shortage.')
    if (status === 'approved' || status === 'partially_approved') return result(hasPurchase ? 2 : 3,
      hasPurchase ? 'Stores has approved stock and linked a purchase request. Waiting for the remaining fulfillment.'
        : status === 'partially_approved' ? 'Stores approved some quantities. Waiting for stock issue.' : 'Approved by Stores. Waiting for stock issue.',
      { purchaseUnconfirmed: !hasPurchase })
    if (status === 'partially_issued') return result(hasPurchase ? 2 : 3,
      'Some stock has been issued. Remaining approved items are still outstanding.', { purchaseUnconfirmed: !hasPurchase })
    if (status === 'issued') return result(3,
      'Approved stock dispatched. Waiting for signed pickup or acknowledgement.', { skipPurchase: !hasPurchase })
    if (status === 'completed') return result(4,
      'Approved stock issue completed and acknowledged.', { skipPurchase: !hasPurchase, complete: true })
  }
  if (kind === 'requisition') {
    if (status === 'draft') return result(0, 'Draft: complete and submit the purchase request.')
    if (status === 'returned') return result(0, 'Returned for correction. Update and resubmit the request.')
    if (status === 'cancelled') return result(0, 'Purchase request cancelled.', { stopped: true })
    if (status === 'rejected') return result(1, 'Purchase request rejected. Review the recorded reason.', { stopped: true })
    if (['submitted', 'hod_approved', 'procurement_approved', 'finance_approved', 'director_approved'].includes(status)) {
      return result(1, 'Waiting for the remaining request approvals.')
    }
    if (status === 'approved') return result(2, 'Request approved. Review supplier offers and prepare the local purchase order (LPO).')
    if (status === 'partially_ordered') return result(2, 'Some items have been ordered. Other approved quantities are still outstanding.')
    if (status === 'ordered') return result(3, 'Approved items ordered. Waiting for supplier deliveries.')
    if (status === 'partially_received') return result(3, 'Some stock has been received; the request is not yet fully fulfilled.')
    if (status === 'fulfilled' || status === 'closed') return result(4, 'Purchase request fulfilled. Approved quantities have been posted.', { complete: true })
  }
  if (kind === 'order') {
    if (status === 'draft') return result(2, 'Purchase order draft: review the quantities and submit for approval.')
    if (status === 'cancelled') return result(2, 'Purchase order cancelled.', { stopped: true })
    if (status === 'rejected') return result(2, 'Purchase order rejected. Review the approval reason.', { stopped: true })
    if (status === 'pending_approval') {
      const steps = Array.isArray(row.approval_steps) ? row.approval_steps as ProgressRow[] : []
      const pending = steps.find(step => text(step.status) === 'pending')
      const actor = pending?.stage_name ? String(pending.stage_name).trim() : ''
      return result(2, actor ? 'Local purchase order waiting for ' + actor + ' approval.' : 'Local purchase order waiting for approval.')
    }
    if (status === 'approved') return result(2, 'Purchase order approved. Print and release it to the supplier.')
    if (status === 'issued') return result(3, 'Purchase order released. Waiting for supplier delivery.')
    if (status === 'partially_received') return result(3, 'Partial delivery recorded. Remaining approved quantities are still outstanding.')
    if (status === 'received') {
      const ids = new Set([row.requisition, ...(Array.isArray(row.source_requisitions) ? row.source_requisitions : [])].map(text).filter(Boolean))
      const fulfilled = ids.size > 0 && [...ids].every(sourceId => requisitions.some(req =>
        text(req.id) === sourceId && ['fulfilled', 'closed'].includes(text(req.status))))
      if (fulfilled) return result(4, 'Full delivery received and linked purchase request(s) fulfilled.', { complete: true })
      return result(3, 'Full delivery recorded. Completion remains subject to fulfillment of the linked purchase request(s).')
    }
  }
  return result(0, 'Progress is unavailable for this status. Refresh the record to check.', { stopped: true })
}
