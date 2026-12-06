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
test('bronze action text has WCAG AA contrast',()=>{
  const lum=hex=>{const a=hex.match(/../g).map(x=>parseInt(x,16)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);return .2126*a[0]+.7152*a[1]+.0722*a[2]}
  for(const bg of ['8D603C','754C2F'])assert.ok((lum('FFFFFF')+.05)/(lum(bg)+.05)>=4.5)
})

test('operational refinements preserve screen scope and expose finance load action',()=>{
  assert.ok(css.includes('/* Phase 2: operational modules.'))
  for(const selector of ['.hr-panel','.ed-panel','.hs-selling-actions','.mc-enterprise','.fr-hotel-profitability','.store-inventory-card','.form-drawer','.market-list-panel'])assert.ok(css.includes(selector))
  const finance=readFileSync(new URL('../../screens/FinancialReports.tsx',import.meta.url),'utf8')
  assert.ok(finance.includes('className="fr-load-primary"'))
  assert.ok(css.includes('.fr-controls button:not(.fr-load-primary)'))
})

test('legacy dark mode receives an equally specific final token override',()=>{
  assert.ok(css.includes('.application-root.screen-app.mode-dark,.application-root.screen-launchpad.mode-dark {'))
  assert.ok(css.includes('--bg:var(--hotel-canvas)!important'))
  assert.ok(css.includes('.neo-sidebar :is(button,a):focus-visible'))
})
test('reference palette foreground/background pairs meet normal text contrast',()=>{
  const lum=hex=>{const c=hex.match(/../g).map(x=>parseInt(x,16)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);return .2126*c[0]+.7152*c[1]+.0722*c[2]}
  for(const [fg,bg] of [['23312E','F6F2E9'],['665F56','FFFCF7'],['786D60','F6F2E9'],['F4FAF8','36514B'],['DCC1A5','36514B'],['EFF6F4','233737'],['C6D7D2','2A4140'],['FFE6D0','4B6660'],['8D603C','F6F2E9'],['E0B58E','233737']]){
    const a=lum(fg),b=lum(bg);assert.ok((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5,fg+' on '+bg)
  }
})

test('approved warm hospitality tokens and Inter quotation typography are present',()=>{
 for(const token of ['--hotel-nav:#36514B','--hotel-canvas:#F6F2E9','--hotel-panel:#FFFCF7','--hotel-gold:#8D603C','--hotel-gold-ink:#FFFFFF','--hotel-line:#E5DCD0'])assert.ok(css.includes(token),token)
 const quotes=readFileSync(new URL('../../quotation-option-one.css',import.meta.url),'utf8')
 assert.ok(!quotes.includes('font-family:Georgia'))
})
