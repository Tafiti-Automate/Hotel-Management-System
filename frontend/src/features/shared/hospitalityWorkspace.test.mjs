import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
const root = new URL('../../', import.meta.url)
const read = p => readFileSync(new URL(p, root), 'utf8')
test('hospitality routes use dedicated permissions and least-privilege roles', () => {
 const access = read('lib/access.ts')
 const nav = read('lib/navigation.ts')
 const shell = read('screens/AppShell.tsx')
 const sidebar = read('components/Sidebar.tsx')
 assert.match(access, /'front-desk-reservations': \['hospitality.view_reservation'\]/)
 assert.match(access, /'bar-pos': \['hospitality.view_poscheck'\]/)
 assert.match(nav, /\/front-desk\/reservations/)
 assert.match(nav, /\/bar\/pos/)
 assert.match(shell, /<ReceptionWorkspace\s*\/>/)
 assert.match(shell, /<BarPosWorkspace\s*\/>/)
 assert.match(sidebar, /bartender: \[/)
})
test('hospitality forms only call protected transaction endpoints', () => {
 const screen = read('screens/HospitalityWorkspaces.tsx')
 assert.ok(screen.includes("createBackendRecord('hospitality-reservations'"))
 assert.ok(screen.includes("createBackendRecord('hospitality-pos-checks'"))
 assert.ok(screen.includes('hospitality-reservations/availability?'))
 assert.ok(screen.includes('hospitality-pos-checks/outlets'))
 assert.ok(screen.includes("'add-line'"))
 assert.ok(!screen.includes("createBackendRecord('sales'"))
})
test('hospitality styles remain scoped and imported before GRN print', () => {
 const style = read('hospitality-workspaces.css')
 const layout = read('../app/layout.tsx')
 assert.ok(style.includes('.hs-workspace'))
 assert.ok(layout.indexOf("hospitality-workspaces.css") < layout.indexOf("grn-reference-exact.css"))
})

test('Phase 1D guest registration and draft POS orders are connected without financial posting',()=>{const screen=read('screens/HospitalityWorkspaces.tsx');assert.ok(screen.includes('hospitality-guests/register'));assert.ok(screen.includes("readBackendRecords('hospitality-guests')"));assert.ok(screen.includes("'add-line'"));assert.ok(screen.includes('hospitality-pos-checks/menu?outlet='));assert.ok(screen.includes('Draft total:'))})

test('Phase 1E workspaces expose guarded check-in and supervisor void, without checkout',()=>{const screen=read('screens/HospitalityWorkspaces.tsx');assert.ok(screen.includes("'check-in'"));assert.ok(screen.includes("'void-line'"));assert.ok(screen.includes('!row.voided_at'));assert.ok(!screen.includes("'check-out'"))})

test('Phase 1F creates folio containers and cashier sessions without posting money',()=>{const screen=read('screens/HospitalityWorkspaces.tsx');assert.ok(screen.includes('hospitality-folios/open'));assert.ok(screen.includes('hospitality-cashier-sessions/open'));assert.ok(screen.includes('No customer payment has been captured.'));assert.ok(screen.includes('No accommodation, POS charge or payment has been posted.'))})

test('reference selling screen exposes operational actions with role and loading guards',()=>{
 const screen=read('screens/HospitalityWorkspaces.tsx')
 assert.ok(screen.includes('title="Restaurant & Bar POS"'))
 assert.ok(screen.includes('aria-label="POS selling actions"'))
 assert.ok(screen.includes("navigateBill('bill')"))
 assert.ok(screen.includes("navigateBill('settle')"))
 assert.ok(screen.includes('disabled={!canDispatch}'))
 assert.ok(screen.includes('loadedCheck!==selectedCheck'))
 assert.ok(screen.includes('hs-selling-products'))
 assert.ok(read('hospitality-workspaces.css').includes('.hs-selling-workspace .hs-selling-pane[hidden]'))
})


test('POS hospitality palette is scoped, preserves dark surfaces and uses gold focus and selection',()=>{
 const style=read('hospitality-workspaces.css')
 const selling=style.slice(style.indexOf('/* Reference Selling Interface'))
 assert.ok(selling.includes('--pos-espresso:#1E2422'))
 assert.ok(selling.includes('--pos-gold:#D4A853'))
 assert.ok(selling.includes('--pos-emerald:#2F6B58'))
 assert.ok(selling.includes('html:not([data-theme="dark"]) .hs-selling-workspace'))
 assert.ok(selling.includes('box-shadow:inset 0 -3px 0 var(--pos-gold)'))
 assert.ok(selling.includes('.hs-selling-workspace .hs-order-total{background:var(--pos-espresso)'))
 assert.ok(!/#(?:142e52|203d61|315d96|a4c7fa|3568a1|78a7ed)/i.test(selling))
})


test('touch-first POS keeps role-gated order writes, category pills and compact order layout',()=>{
 const screen=read('screens/HospitalityWorkspaces.tsx');const style=read('hospitality-workspaces.css');const access=read('lib/access.ts')
 assert.ok(access.includes("'bar-pos': ['bartender', 'waiter', 'bar supervisor', 'cashier']"))
 assert.ok(screen.includes('hs-category-pills'));assert.ok(screen.includes('hs-current-order'));assert.ok(screen.includes('hs-order-list'))
 assert.ok(screen.includes("void addOrderLine(val(row.id),'1','')"));assert.ok(screen.includes('addLock.current'));assert.ok(screen.includes('expected_price:val(product.price)'))
 assert.ok(screen.includes('pendingAdd.current?.reference'));assert.ok(screen.includes('Review / Print Bill'));assert.ok(screen.includes('Custom quantity / kitchen note'))
 assert.ok(style.includes('.hs-selling-workspace .hs-current-order{position:sticky'));assert.ok(style.includes('repeat(4,minmax(0,1fr))'))
})
