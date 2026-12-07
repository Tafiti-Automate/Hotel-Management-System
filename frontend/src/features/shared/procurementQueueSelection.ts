type QueueRow={id?:unknown;status?:unknown}
const text=(v:unknown)=>v==null?'':String(v)
/** Keep the current selection; never jump to a different record while reviewing it. */
export function nextQueueOrder(current:string,rows:QueueRow[]):string {
  return current||text(rows[0]?.id)
}
/** create-allocated-lpos returns a list of drafts, including for one supplier. */
export function initialDraftSelection(result:unknown):{order?:string}{
  const rows=Array.isArray(result)?result:[result]
  const first=rows.find(row=>row&&typeof row==='object'&&row.status==='draft'&&row.id)
  return first?{order:text(first.id)}:{}
}
