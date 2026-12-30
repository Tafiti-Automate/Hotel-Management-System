import type { Metadata } from 'next'
import { ProductBrandProvider } from '../src/state/ProductBrandContext'
import type { ReactNode } from 'react'
import '@fontsource/inter/400.css'
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import '@fontsource/jetbrains-mono/400.css'
import '@fontsource/jetbrains-mono/600.css'
import '../src/tailwind.css'
import '../src/index.css'
import '../src/enterprise.css'
/* Shared ds-* base controls must load before themed overrides, for every role. */
import '../src/department-supply.css'
import '../src/hotel-ui-v2.css'
import '../src/workspace-v2.css'
import '../src/quotation-option-one.css'
import '../src/dashboard-v2.css'
import '../src/enterprise-redesign.css'
import '../src/enterprise-foundation.css'
import '../src/materials-control.css'
import '../src/operational-blueprint.css'
/* Restore the base department request, summary and responsive workspace grids. */
import '../src/responsive.css'
import '../src/mc-enterprise.css'
/* UI V3 production layer. These are shared application assets, not route-local styles. */
import '../src/reports-production.css'
import '../src/report-view-production.css'
import '../src/financial-reports.css'
import '../src/ui-v3.css'
import '../src/ui-v3-runtime-fixes.css'
/* The approved corporate shell is the final visual override. */
import '../src/approved-hotel-gui.css'
/* Mandatory Enterprise Hospitality Precision design system. */
import '../src/hospitality-precision.css'
/* Final approved five-screen visual foundation, shared by every role. */
import '../src/hotel-evergreen-unified.css'
/* Phase 1: canonical semantic tokens and opt-in shared controls; page-specific rules follow. */
import '../src/design-foundation.css'
/* Receiving command-centre refinement; GRN document print overrides remain last. */
import '../src/receiving-workspace.css'
/* Shared procurement and supplier-return command-centre presentation. */
import '../src/procurement-workspace.css'
import '../src/hospitality-workspaces.css'
/* Page-scoped final fixes: Department Requisitions master/detail + Article selector. */
import '../src/department-requisitions-fix.css'
import '../src/market-lists.css'
/* Printed GRNs use the exact supplied A4 landscape document structure. */
import '../src/grn-reference-exact.css'
/* Kalibu-style HR and payroll management: scoped to hr-workspace. */
import '../src/hr-workspaces.css'
import '../src/employee-directory.css'

import '../src/hotel-auth-green.css'
import '../src/enterprise-refinement.css'
/* Premium slate, gold and mist visual system — screen-only final layer. */
import '../src/hotel-slate-gold.css'
import '../src/security-centre.css'
import '../src/supplier-directory-premium.css'
/* Final screen-only readability layer; document printing remains separate. */
import '../src/operational-typography.css'
import '../src/pos-report-centre.css'
/* Shared interaction primitives, scoped to screen media; no document-print changes. */
import '../src/fluid-enterprise.css'
/* Retail-specific layout refinements inherit the shared hotel evergreen palette. */
import '../src/retail-midnight.css'
import '../src/i3-brand.css'
import '../src/shell-layout.css'
import '../src/premium-interaction.css'
import '../src/row-actions.css'
import '../src/record-detail-premium.css'
import '../src/front-office-calendar.css'
import '../src/guest-lifecycle.css'
import '../src/guest-services.css'

// Keep the static shell deployment-neutral; the same-origin brand endpoint assigns
// the exact product identity before the client application becomes visible.
export const metadata: Metadata = {
  title: 'Business Management System',
  description: 'Procurement, inventory, finance, sales, hospitality and administration.',
}

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return <html lang="en" data-product-brand="tafiti">
    <body><ProductBrandProvider>{children}</ProductBrandProvider></body>
  </html>
}
