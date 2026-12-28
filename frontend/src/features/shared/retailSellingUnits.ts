// Catalogue quantities are advisory; the server validates the complete basket
// against live combined stock and FEFO eligibility before payment.
type SellingUnit = { weighted: boolean; available_packs: string }
export function sellableQuantity(offer: SellingUnit): number {
  const n = Number(offer.available_packs)
  if (!Number.isFinite(n) || n <= 0) return 0
  return offer.weighted ? n : Math.floor(n)
}
export function sellingQuantityIssue(quantity: string, weighted: boolean): string | null {
  if (!/^\d{1,6}(\.\d{1,4})?$/.test(quantity) || Number(quantity) <= 0)
    return 'Enter a positive quantity (up to six whole digits and four decimal places).'
  if (!weighted && !Number.isInteger(Number(quantity)))
    return 'Enter a whole selling-unit quantity. This item cannot be sold as part of a pack.'
  return null
}
export function nextScannedQuantity(offer: SellingUnit, current: string | undefined): string {
  const available = sellableQuantity(offer)
  if (available <= 0) throw new Error('No complete selling unit is available.')
  if (current !== undefined) {
    const issue = sellingQuantityIssue(current, offer.weighted)
    if (issue) throw new Error(issue)
  }
  // Weighted offers retain their editable quantity; a scan does not assert
  // the weight measured on the scale. The confirmed quote is authoritative.
  const next = Number((Number(current ?? '0') + 1).toFixed(4))
  if (next > 999999) throw new Error('Basket quantity limit exceeded.')
  if (!offer.weighted && next > available)
    throw new Error('Not enough complete selling units. Check the stock or select a smaller selling unit.')
  return String(next)
}
