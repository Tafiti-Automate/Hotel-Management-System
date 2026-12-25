/** Display and input guards for existing stocktake workflows. Posting/authorisation remain server-side. */
export type CountLine = {id?: unknown; physical_quantity?: unknown; system_quantity?: unknown; variance?: unknown; variance_value?: unknown; closing_value?: unknown; note?: unknown; batches?: CountLine[]}
export type CountText = Record<string,string>
export function normalCount(value: unknown): string {
  const raw = String(value ?? '').trim()
  return /^(?:\d+(?:\.\d{0,4})?|\.\d{1,4})$/.test(raw)
    ? (raw.startsWith('.') ? '0'+raw : raw).replace(/^0+(?=\d)/,'').replace(/(\.\d*?[1-9])0+$|\.0*$/,'$1')
    : raw
}
export function countedValue(value: unknown): boolean {
  const raw = String(value ?? '').trim()
  return /^(?:\d+(?:\.\d{1,4})?|\.\d{1,4})$/.test(raw) && normalCount(raw).split('.')[0].length <= 10
}
export function stocktakeCoverage(lines: CountLine[], draft: CountText) {
  const entries = lines.map(line=>{
    const key=String(line.id)
    const saved=normalCount(line.physical_quantity)
    const input=Object.prototype.hasOwnProperty.call(draft,key)? normalCount(draft[key]):saved
    return {key,saved,input,recorded:countedValue(saved),changed:input!==saved,invalid:input!==saved&&!countedValue(input)}
  })
  return {total:entries.length,recorded:entries.filter(e=>e.recorded).length,remaining:entries.filter(e=>!e.recorded).length,dirty:entries.filter(e=>e.changed).length,invalid:entries.filter(e=>e.invalid).length}
}
export function monthLineComplete(line: CountLine, counts: CountText, batchCounts: CountText): boolean {
  return countedValue(counts[String(line.id)]) && (line.batches || []).every(batch=>countedValue(batchCounts[String(batch.id)]))
}
export function monthLineChanged(line: CountLine, counts: CountText, batchCounts: CountText): boolean {
  return normalCount(counts[String(line.id)])!==normalCount(line.physical_quantity)
    || (line.batches || []).some(batch=>normalCount(batchCounts[String(batch.id)])!==normalCount(batch.physical_quantity))
}
export function monthLineNeedsNote(line: CountLine): boolean {
  const changed = (before:unknown,after:unknown) => countedValue(before)&&countedValue(after)&&normalCount(before)!==normalCount(after)
  return changed(line.system_quantity,line.physical_quantity)||(line.batches||[]).some(batch=>changed(batch.system_quantity,batch.physical_quantity))
}
export function stocktakeEntryStep(status:string, coverage:ReturnType<typeof stocktakeCoverage>):{stage:string;next:string}{
  if(status==='draft'||status==='in_progress'){
    if(!coverage.total)return {stage:'Prepare count',next:'Populate the blind sheet, then count each article physically.'}
    if(coverage.invalid)return {stage:'Count in progress',next:'Correct invalid or blank edited quantities before saving.'}
    if(coverage.dirty)return {stage:'Count in progress',next:'Save changed quantities before submitting or leaving the sheet.'}
    if(coverage.remaining)return {stage:'Count in progress',next:'Count all remaining articles. Enter zero only when none was physically found.'}
    return {stage:'Ready to submit',next:'All quantities are recorded. Submit for independent Finance review.'}
  }
  if(status==='submitted')return {stage:'Finance review',next:'Count locked; awaiting independent Financial Manager approval.'}
  if(status==='approved')return {stage:'Approved; not posted',next:'Cost Control may apply variances only after verifying acquisition cost, batch evidence and the open period.'}
  if(status==='applied')return {stage:'Posted and locked',next:'Review recorded differences. Any correction requires a separate linked count.'}
  return {stage:status==='cancelled'?'Cancelled':'Status unavailable',next:'No posting action is available for this state.'}
}
