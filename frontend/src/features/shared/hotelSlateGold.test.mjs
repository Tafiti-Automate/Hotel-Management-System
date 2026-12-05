import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
const layout=readFileSync(new URL('../../../app/layout.tsx',import.meta.url),'utf8')
const css=readFileSync(new URL('../../hotel-slate-gold.css',import.meta.url),'utf8')
test('premium palette loads after the legacy visual overrides and is screen-only',()=>{
  assert.ok(layout.indexOf("import '../src/hotel-slate-gold.css'")>layout.indexOf("import '../src/enterprise-refinement.css'"))
  assert.ok(css.includes('@media screen {'))
  for(const selector of ['.neo-sidebar','.neo-header','.neo-workspace','.screen-launchpad','.hotel-auth-page','.mode-dark','.hs-selling-workspace','.quote-v2'])assert.ok(css.includes(selector))
})
test('gold action text has WCAG AA contrast',()=>{
  const lum=hex=>{const a=hex.match(/../g).map(x=>parseInt(x,16)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);return .2126*a[0]+.7152*a[1]+.0722*a[2]}
  for(const bg of ['D4A62A','C3921C'])assert.ok((lum(bg)+.05)/(lum('23312E')+.05)>=4.5)
})

test('operational refinements preserve screen scope and expose finance load action',()=>{
  assert.ok(css.includes('/* Phase 2: operational modules.'))
  for(const selector of ['.hr-panel','.ed-panel','.hs-selling-actions','.mc-enterprise','.fr-hotel-profitability','.store-inventory-card','.form-drawer','.market-list-panel'])assert.ok(css.includes(selector))
  const finance=readFileSync(new URL('../../screens/FinancialReports.tsx',import.meta.url),'utf8')
  assert.ok(finance.includes('className="fr-load-primary"'))
  assert.ok(css.includes('.fr-controls button:not(.fr-load-primary)'))
})
