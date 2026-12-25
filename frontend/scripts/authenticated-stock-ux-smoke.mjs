// Real browser acceptance using only the disposable inventory fixture.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
if(process.env.AXIS_DISPOSABLE_BROWSER_CI!=='1'||!process.env.AXIS_BROWSER_CI_PASSWORD)throw new Error('Disposable browser CI only')
const origin='http://localhost:3000',name='Synthetic procurement article',store='Synthetic Purchasing Store'
const browser=await chromium.launch({headless:true,timeout:30000})
await mkdir('visual-artifacts',{recursive:true})
const failures=[],forbiddenMutations=[]
async function login(username){
 const context=await browser.newContext({viewport:{width:1280,height:900}})
 const page=await context.newPage();page.setDefaultTimeout(30000);page.setDefaultNavigationTimeout(30000)
 page.on('response',r=>{if(r.url().startsWith(origin+'/api/')&&r.status()>=500)failures.push(new URL(r.url()).pathname+': '+r.status())})
 page.on('request',r=>{const u=new URL(r.url());if(u.origin===origin&&['POST','PATCH','PUT','DELETE'].includes(r.method())&&(u.pathname.includes('/inventory-balances/')||/\/stock-counts\/[^/]+\/(apply|approve)\//.test(u.pathname)))forbiddenMutations.push(u.pathname)})
 await page.goto(origin+'/login')
 await page.getByLabel('Username or email',{exact:true}).fill(username)
 await page.getByLabel('Password',{exact:true}).fill(process.env.AXIS_BROWSER_CI_PASSWORD)
 const [session]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),page.getByRole('button',{name:'LOGIN',exact:true}).click()])
 assert.equal(session.status(),200)
 await page.getByRole('button',{name:'Operating workspace'}).filter({hasText:'Hotel'}).waitFor()
 return {context,page}
}
async function stock(page){
 await page.goto(origin+'/inventory/stock-on-hand')
 await page.getByRole('heading',{name:'Stock on Hand',exact:true}).waitFor()
 const row=page.locator('.soh-table tbody tr').filter({hasText:name})
 await row.waitFor()
 assert.match(await row.locator('td').nth(2).innerText(),/qa-unit/i)
 for(const [column,expected] of [[3,20],[4,4],[5,2],[6,14]]){
  const value=(await row.locator('td').nth(column).innerText()).match(/\d+(?:\.\d+)?/)
  assert.equal(Number(value?.[0]),expected,'Stock measure column '+column)
 }
 return row
}
let current
try{
 current=await login('qa-hotel-storekeeper')
 const keeper=current.page
 await stock(keeper)
 await keeper.getByRole('button',{name:'View stock detail for '+name+' at '+store}).click()
 await keeper.getByRole('dialog',{name:'Stock balance details'}).waitFor()
 await keeper.screenshot({path:'visual-artifacts/real-stock-balance-detail.png',fullPage:true})
 await keeper.goto(origin+'/inventory/stock-on-hand')
 await keeper.locator('#main-workspace').getByRole('button',{name:'Batches & expiry',exact:true}).click()
 await keeper.getByRole('heading',{name:'Inventory batches and expiry',exact:true}).waitFor()
 const expired=keeper.locator('.axis-batch-table tbody tr').filter({hasText:'QA-EXPIRED'})
 await expired.waitFor()
 assert.match(await expired.innerText(),/Expired/)
 assert.match(await expired.innerText(),/qa-unit/)
 await keeper.getByRole('button',{name:'Expired dates',exact:true}).click()
 await expired.waitFor()
 await keeper.locator('.axis-batch-table tbody tr').filter({hasText:'QA-EXPIRING'}).waitFor({state:'detached'})
 assert.equal(await keeper.locator('.axis-batch-table tbody tr').filter({hasText:'QA-EXPIRING'}).count(),0)
 await keeper.screenshot({path:'visual-artifacts/real-stock-batch-expiry.png',fullPage:true})
 assert.equal(await keeper.getByRole('navigation',{name:'Primary navigation'}).getByRole('button',{name:'Manage inventory',exact:true}).count(),0)
 await current.context.close()
 current=await login('qa-hotel-controller')
 const cc=current.page
 await stock(cc)
 await cc.locator('#main-workspace').getByRole('button',{name:'Batches & expiry',exact:true}).waitFor()
 await cc.goto(origin+'/stocktake/control')
 await cc.getByRole('heading',{name:'Manage Inventory',exact:true}).waitFor()
 await cc.getByRole('cell',{name:'QA-STOCK-COUNT',exact:true}).click()
 const field=cc.getByLabel('Physical quantity for '+name,{exact:true})
 await field.waitFor()
 const submit=cc.getByRole('button',{name:'Submit saved count',exact:true})
 assert.equal(await submit.isDisabled(),true,'Blank physical count must not be submitted')
 assert.doesNotMatch(await cc.locator('.store-inventory-count-table thead').innerText(),/System quantity|Variance|Theoretical/i)
 await field.fill('0')
 assert.equal(await submit.isDisabled(),true,'Unsaved explicit zero must not be submitted')
 const [saved]=await Promise.all([cc.waitForResponse(r=>/\/api\/v1\/stock-count-items\//.test(new URL(r.url()).pathname)&&r.request().method()==='PATCH'),cc.getByRole('button',{name:'Save physical quantities',exact:true}).click()])
 assert.equal(saved.status(),200)
 const record=await saved.json()
 assert.equal(Number(record.physical_quantity),0)
 assert.equal('system_quantity' in record,false,'Blind physical count must not reveal theoretical stock')
 await cc.waitForFunction(()=>Array.from(document.querySelectorAll('button')).some(b=>b.textContent?.trim().includes('Submit saved count')&&!b.disabled))
 await cc.screenshot({path:'visual-artifacts/real-stocktake-saved-zero.png',fullPage:true})
 const [submitted]=await Promise.all([cc.waitForResponse(r=>/\/api\/v1\/stock-counts\/[^/]+\/submit\//.test(new URL(r.url()).pathname)&&r.request().method()==='POST'),submit.click()])
 assert.equal(submitted.status(),200)
 assert.equal((await submitted.json()).status,'submitted')
 await cc.getByText('Submitted — awaiting independent Financial Manager approval.',{exact:true}).waitFor()
 await stock(cc)
 await cc.emulateMedia({reducedMotion:'reduce'})
 await cc.setViewportSize({width:390,height:844})
 await cc.waitForFunction(()=>document.querySelector('.neo-app-main')?.getBoundingClientRect().left<=2)
 await cc.locator('.soh-mobile-card').filter({hasText:name}).waitFor()
 const shortcuts=cc.locator('#main-workspace .soh-reference-actions .soh-refresh')
 assert.equal(await shortcuts.evaluateAll(buttons=>buttons.length>=1&&buttons.every(button=>parseFloat(getComputedStyle(button).fontSize)>=11&&button.clientWidth>=100)),true,'Mobile stock shortcuts must retain readable text labels')
 assert.equal(await cc.locator('.soh-kpis').evaluate(grid=>grid.scrollWidth<=grid.clientWidth+1),true,'Mobile stock summary cards must fit without clipping')
 await cc.screenshot({path:'visual-artifacts/real-stock-on-hand-mobile.png',fullPage:true})
 assert.deepEqual(forbiddenMutations,[],'Receiving/count visibility cannot mutate stock or independently approve/adjust count')
 assert.deepEqual(failures,[],'No unexpected API 5xx')
 console.log('Real browser inventory: assigned store physical/reserved/quarantined/available, expiry scope, Cost Control blind explicit-zero save, unsaved guard, independent review and no stock mutation passed.')
}catch(error){
 if(current)await current.page.screenshot({path:'visual-artifacts/real-stock-ux-failure.png',fullPage:true}).catch(()=>{})
 throw error
}finally{
 if(current)await current.context.close().catch(()=>{})
 await browser.close()
}
