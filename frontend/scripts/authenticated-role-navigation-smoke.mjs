// Real browser authentication, actual Django role/outlet data, no live transactions.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
if(process.env.AXIS_DISPOSABLE_BROWSER_CI!=='1'||!process.env.AXIS_BROWSER_CI_PASSWORD)throw new Error('Disposable browser CI only')
const origin='http://localhost:3000',password=process.env.AXIS_BROWSER_CI_PASSWORD
const launch=()=>chromium.launch({headless:true,timeout:30000,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage','--single-process','--no-zygote']}:{})})
let browser=await launch()
async function closeContext(context){await context.close();if(process.env.AXIS_TEST_CHROMIUM){await browser.close();browser=await launch()}}
await mkdir('visual-artifacts',{recursive:true})
const failures=[]
async function login(username,viewport={width:1280,height:900}){
 const context=await browser.newContext({viewport})
 const page=await context.newPage();page.setDefaultTimeout(30000)
 page.on('response',r=>{if(r.url().startsWith(origin+'/api/')&&r.status()>=500)failures.push(new URL(r.url()).pathname+': '+r.status())})
 await page.goto(origin+'/login')
 await page.getByLabel('Username or email',{exact:true}).fill(username)
 await page.getByLabel('Password',{exact:true}).fill(password)
 const [session]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),page.getByRole('button',{name:'LOGIN',exact:true}).click()])
 assert.equal(session.status(),200)
 await page.getByRole('button',{name:'Operating workspace'}).filter({hasText:'Hotel'}).waitFor()
 return {context,page}
}
let current
try{
 current=await login('qa-hotel-chef',{width:390,height:844})
 const chef=current.page
 await chef.locator('.neo-workspace[data-route="kitchen-display"]').waitFor()
 await chef.getByRole('heading',{name:'Kitchen Display System'}).waitFor()
 assert.equal(await chef.getByText('QA-KOT-ASSIGNED',{exact:true}).count(),0)
 await chef.getByLabel('Account password',{exact:true}).fill(password)
 const [verified]=await Promise.all([chef.waitForResponse(r=>/hospitality-kitchen-tickets\/verify-access\/?$/.test(new URL(r.url()).pathname)&&r.request().method()==='POST'),chef.getByRole('button',{name:'Access kitchen queue'}).click()])
 assert.equal(verified.status(),200)
 const ticket=chef.locator('.hs-kot-card').filter({hasText:'QA-KOT-ASSIGNED'})
 await ticket.waitFor()
 assert.equal(await chef.getByText('QA-KOT-UNASSIGNED',{exact:true}).count(),0)
 await chef.getByText('Synthetic no onions',{exact:true}).waitFor()
 await chef.getByLabel('Find kitchen ticket').fill('NO-MATCH')
 assert.equal(await chef.locator('.hs-kot-card').count(),0)
 await chef.getByRole('button',{name:'Clear filters',exact:true}).click()
 await ticket.waitFor()
 await chef.getByRole('button',{name:/^New /}).click()
 assert.equal(await chef.locator('.hs-kitchen-column').count(),1)
 await chef.getByRole('button',{name:/^All stages/}).click()
 const [polled]=await Promise.all([chef.waitForResponse(r=>/hospitality-kitchen-tickets\/?$/.test(new URL(r.url()).pathname)&&r.request().method()==='GET',{timeout:20000}),chef.getByText('Auto-refresh every 15 seconds while visible.',{exact:true}).waitFor()])
 assert.equal(polled.status(),200)

 await ticket.getByText('Synthetic QA Restaurant · Check QA-CHECK-ASSIGNED',{exact:true}).waitFor()
 for(const [label,action] of [['Mark seen','seen'],['Start preparation','start'],['Mark ready','ready']]){
  const [result]=await Promise.all([chef.waitForResponse(r=>new URL(r.url()).pathname.includes('/hospitality-kitchen-tickets/')&&new URL(r.url()).pathname.replace(/\/$/,'').endsWith('/'+action)&&r.request().method()==='POST'),ticket.getByRole('button',{name:label,exact:true}).click()])
  assert.equal(result.status(),200)
 }
 await chef.locator('.hs-kot-card.hs-kot-ready').filter({hasText:'QA-KOT-ASSIGNED'}).waitFor()
 assert.ok(await chef.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Kitchen queue fits mobile')
 await chef.screenshot({path:'visual-artifacts/real-chef-kitchen-mobile.png',fullPage:true})
 await chef.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')))
 const menu=chef.getByRole('navigation',{name:'Primary navigation'})
 await menu.getByRole('button',{name:'Kitchen queue',exact:true}).waitFor()
 assert.equal(await menu.locator('[data-route="pos-operations-management"]').count(),0)
 await closeContext(current.context);current=undefined
 current=await login('qa-hotel-fb')
 const fb=current.page
 await fb.locator('.neo-workspace[data-route="pos-operations-management"]').waitFor()
 await fb.getByRole('heading',{name:'POS Membership, Reservations & Tables'}).waitFor()
 await fb.getByRole('option',{name:'Synthetic QA Restaurant',exact:true}).first().waitFor({state:'attached'})
 assert.equal(await fb.getByRole('option',{name:'Synthetic QA Restaurant',exact:true}).count(),1,'One assigned outlet controls table and reservation panels')
 for(const [action,title] of [['Add table','Add POS table'],['New reservation','New restaurant reservation']]){
  await fb.getByRole('button',{name:action,exact:true}).click()
  const dialog=fb.getByRole('dialog',{name:title,exact:true})
  await dialog.getByText('Synthetic QA Restaurant',{exact:true}).waitFor()
  await dialog.getByRole('button',{name:'Cancel',exact:true}).click()
 }
 assert.equal(await fb.getByRole('option',{name:'Synthetic Unassigned Restaurant',exact:true}).count(),0)
 await fb.locator('table').getByText('QA-ASSIGNED',{exact:true}).waitFor()
 assert.equal(await fb.getByText('QA-UNASSIGNED',{exact:true}).count(),0)
 assert.equal(await fb.getByRole('navigation',{name:'Primary navigation'}).getByRole('button',{name:'Kitchen queue',exact:true}).count(),0)
 await fb.screenshot({path:'visual-artifacts/real-fb-management.png',fullPage:true})
 await closeContext(current.context);current=undefined
 current=await login('qa-hotel-controller',{width:390,height:844})
 const cc=current.page
 await cc.locator('.neo-workspace[data-route="dashboard"]').waitFor()
 await cc.getByRole('region',{name:'Start your work'}).waitFor()
 assert.ok(await cc.locator('.neo-metric-grid').evaluate(el=>el.scrollWidth<=el.clientWidth+1),'Mobile KPI cards are fully visible')
 assert.ok(await cc.locator('.neo-metric-card').evaluateAll(cards=>cards.every(card=>{const icon=card.querySelector('.neo-metric-icon'),copy=card.querySelector('.neo-metric-copy');return !!icon&&!!copy&&icon.getBoundingClientRect().right<=copy.getBoundingClientRect().left-2})), 'Mobile KPI icons never overlap readable labels')
 await cc.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')))
 const nav=cc.getByRole('navigation',{name:'Primary navigation'})
 await nav.getByRole('button',{name:'Overview',exact:true}).waitFor()
 assert.equal(await nav.locator('.neo-nav-item').first().getAttribute('data-route'),'dashboard')
 await cc.getByLabel('Find a menu').fill('expiry batches')
 await nav.getByRole('button',{name:'Batches & expiry',exact:true}).waitFor()
 assert.equal(await nav.locator('.neo-nav-item').count(),1)
 await cc.getByRole('button',{name:'Clear menu search'}).click()
 await cc.screenshot({path:'visual-artifacts/real-role-navigation-mobile.png',fullPage:true})
 assert.deepEqual(failures,[])
 console.log('Role navigation actual browser: Chef login and assigned KOT transitions; F&B outlet isolation and role-only entry; Cost Control pinned home and permitted menu search passed.')
}finally{if(current)await current.context.close();await browser.close()}
