export function emptyWasteForm() {
  return { outlet: '', item: '', unit: '', quantity: '', usage_group: '', reason_code: 'prep_spoilage', note: '' }
}

export type WasteOperation = { requestId: string, form: ReturnType<typeof emptyWasteForm> }

/** Persist only the in-progress operation in this browser tab, scoped by account
 * and property. The server UUID remains stable over ambiguous HTTP responses. */
export function loadWasteOperation(key: string, storage?: Storage): WasteOperation | null {
  try {
    const pending = JSON.parse((storage ?? sessionStorage).getItem(key) ?? 'null') as WasteOperation | null
    if (!pending || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(pending.requestId)) return null
    if (!pending.form || !Object.keys(emptyWasteForm()).every(k => typeof pending.form[k as keyof WasteOperation['form']] === 'string')) return null
    return pending
  } catch { return null }
}

export function saveWasteOperation(key: string, operation: WasteOperation | null, storage?: Storage) {
  try {
    const target = storage ?? sessionStorage
    if (operation) target.setItem(key, JSON.stringify(operation))
    else target.removeItem(key)
  } catch { /* Storage disabled: the same mounted screen still retains the key. */ }
}
