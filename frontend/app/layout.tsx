import type { Metadata } from 'next'
import { requestProductBrand } from '../src/lib/serverProductBrand'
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
/* Isolated supermarket design tokens; never override the legacy hotel shell. */
import '../src/retail-midnight.css'
import '../src/i3-brand.css'

export async function generateMetadata(): Promise<Metadata> {
  const brand = await requestProductBrand()
  return { title: brand.name, description: `${brand.description} — procurement, inventory, finance, sales, hospitality and administration.` }
}

export default async function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  const brand = await requestProductBrand()
  return <html lang="en" data-product-brand={brand.id}>
    <body><ProductBrandProvider brandId={brand.id}>{children}</ProductBrandProvider></body>
  </html>
}
