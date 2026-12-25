/** Presentation of persisted stock custody, never a substitute for server posting/approval. */
export type MovementRow = Record<string, unknown>
export type MovementState = { key: string; label: string; detail: string; tone: 'good' | 'warn' | 'neutral' }

export function recordedAmount(value: unknown): string {
  if (typeof value !== 'number' && typeof value !== 'string') return 'Not recorded'
  const raw = String(value).trim()
  return /^-?\d+(?:\.\d+)?$/.test(raw) && Number.isFinite(Number(raw)) ? raw : 'Not recorded'
}

export const positiveMovementQuantity = (value: unknown): boolean =>
  typeof value === 'string' && /^\d+(?:\.\d{1,4})?$/.test(value.trim()) && Number.isFinite(Number(value)) && Number(value) > 0

const state = (key: string, label: string, detail: string, tone: MovementState['tone'] = 'neutral'): MovementState => ({key,label,detail,tone})
const value = (raw: unknown) => typeof raw === 'string' ? raw.trim() : ''
export function issueMovement(row: MovementRow): MovementState {
  const status = value(row.fulfillment_status)
  if (status === 'completed' && row.inventory_changes_applied === true)
    return state('completed','Completed · signed pickup','The recorded department pickup is complete. Do not dispatch or acknowledge again.','good')
  if (status === 'in_transit' && row.inventory_changes_applied === true)
    return state('in_transit','In transit · awaiting signed pickup','Stores have dispatched the goods. Only the requesting department supervisor can sign pickup; consumption posts on that signed pickup.','warn')
  if (row.inventory_changes_applied === false)
    return state('draft',status === 'packed' ? 'Packed · not dispatched' : 'Draft · not dispatched','Physical stock has not been dispatched by this issue. The assigned Storekeeper must process the approved request.','warn')
  if (row.inventory_changes_applied === true && (row.received_by || row.received_by_name))
    return state('legacy_acknowledged','Posted · acknowledgement recorded','Historical issue with recorded receiver evidence; verify the original voucher for transit details.','good')
  if (row.inventory_changes_applied === true)
    return state('legacy_unacknowledged','Posted · acknowledgement outstanding','A historical issue has been posted, but the receiver is not recorded. Only the assigned requesting supervisor may complete the record.','warn')
  return state('unknown','Status not recorded','Refresh the authoritative record before taking action.')
}
export function transferMovement(row: MovementRow): MovementState {
  const status = value(row.status)
  if (status === 'completed' && row.inventory_changes_applied === true)
    return state('completed','Received · completed','The destination receipt is recorded. The transfer is locked.','good')
  if (status === 'in_transit')
    return state('in_transit','In transit · awaiting destination receipt','Source stock has been dispatched; only the assigned destination Storekeeper can confirm physical receipt.','warn')
  if (status === 'pending' && row.approved_by)
    return state('approved_pending','Approved · awaiting dispatch','The source Storekeeper may dispatch this approved transfer. It may no longer be edited.','warn')
  if (status === 'pending' && row.inventory_changes_applied === false)
    return state('pending','Draft · awaiting approval','Add article lines and submit for the recorded approval before dispatch.','warn')
  if (status === 'cancelled' || status === 'rejected')
    return state(status,status === 'cancelled' ? 'Cancelled' : 'Rejected','This transfer is not ready for dispatch.')
  return state('unknown','Status requires verification','Refresh the authoritative transfer record before acting.')
}
export function returnMovement(row: MovementRow): MovementState {
  if (row.inventory_changes_applied === true)
    return state('posted','Posted · restored to stock','The return was posted from signed issue evidence. Quantities are locked.','good')
  if (row.inventory_changes_applied === false)
    return state('draft','Draft · not restored','Record the actual articles from signed departmental issues before posting. No stock is restored by a draft.','warn')
  return state('unknown','Posting not recorded','Refresh the record to confirm whether goods were restored.')
}
export function supplierReturnMovement(row: MovementRow): MovementState {
  const rejectedAtReceiving = row.source === 'receiving_rejection'
  const originKnown = row.source === 'stock_on_hand' || rejectedAtReceiving
  const stockNote = !originKnown ? 'Stock origin not recorded; verify linked GRN.' : rejectedAtReceiving ? 'Rejected at receiving; never added to stock.' : 'Previously accepted stock.'
  switch (row.status) {
    case 'pending': return state('pending','Awaiting Cost Controller',stockNote + (row.source === 'stock_on_hand' ? ' Reported quantity is held from use pending review.' : '') ,'warn')
    case 'approved': return state('approved','Approved · awaiting supplier dispatch',stockNote + ' Approval alone is not dispatch.','warn')
    case 'rejected': return state('rejected','Not approved',stockNote + (row.source === 'stock_on_hand' ? ' Quarantine hold released by rejection.' : ''))
    case 'dispatched': return row.supplier_acknowledged_at
      ? state('acknowledged','Dispatched · supplier acknowledged',stockNote + ' Supplier acknowledgement is recorded. Credit note reference is evidence, not payment.','good')
      : state('dispatched','Dispatched · acknowledgement outstanding',stockNote + ' Obtain supplier acknowledgement and record its reference.','warn')
    default: return state('unknown','Status not recorded','Review the source record before acting.')
  }
}
export function wasteMovement(row: MovementRow): MovementState {
  const posting = row.inventory_changes_applied === true ? 'Stock adjustment posted.' : row.inventory_changes_applied === false ? 'Stock adjustment not posted.' : 'Stock posting not recorded.'
  switch(row.status) {
    case 'draft': return state('draft','Draft',posting,'warn')
    case 'submitted': return state('submitted','Awaiting review',posting + ' Cost Control / HOD review is a separate step.','warn')
    case 'reviewed': return state('reviewed','Reviewed',posting,'good')
    case 'flagged': return state('flagged','Flagged for investigation',posting + ' Flagging is not a stock reversal.','warn')
    default: return state('unknown','Status not recorded',posting)
  }
}
