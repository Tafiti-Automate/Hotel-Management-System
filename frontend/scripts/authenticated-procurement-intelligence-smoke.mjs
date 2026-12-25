// Authenticated browser acceptance for the read-only Procurement Intelligence Centre.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'

if (process.env.AXIS_DISPOSABLE_BROWSER_CI !== '1' || !process.env.AXIS_BROWSER_CI_PASSWORD) {
  throw new Error('Run only against the disposable browser CI fixture.')
}
const origin='http://localhost:3000'
const browser=await chromium.launch({headless:true,timeout:30000})
const context=await browser.newContext({viewport:{width:1280,height:900}})
const page=await context.newPage()
page.setDefaultTimeout(30000)
await mkdir('visual-artifacts',{recursive:true})
const failures=[],mutations=[]
page.on('response',r=>{if(r.url().startsWith(origin+'/api/')&&r.status()>=500)failures.push(new URL(r.url()).pathname+': '+r.status())})
page.on('request',r=>{const u=new URL(r.url());if(u.origin===origin&&/\/api\/v1\/(purchase-orders|requisitions|requisition-items|reports\/procurement-intelligence)\//.test(u.pathname)&&['POST','PUT','PATCH','DELETE'].includes(r.method()))mutations.push(u.pathname)})
const chip=()=>page.getByRole('button',{name:'Operating workspace'})
async function openCentre(){
 const nav=page.getByRole('navigation',{name:'Primary navigation'})
 await nav.waitFor()
 const search=page.getByRole('searchbox',{name:'Find a menu'})
 if(await search.isVisible())await search.fill('Procurement Intelligence Centre')
 const supplier=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/reports/procurement-intelligence/suppliers/'&&r.request().method()==='GET')
 const workflow=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/reports/procurement-intelligence/workflow/'&&r.request().method()==='GET')
 await nav.getByRole('button',{name:'Procurement Intelligence Centre',exact:true}).click()
 await page.getByRole('heading',{name:'Procurement Intelligence Centre',exact:true}).waitFor()
 const [s,w]=await Promise.all([supplier,workflow])
 assert.equal(s.status(),200); assert.equal(w.status(),200)
 return [await s.json(),await w.json()]
}
try {
 await page.goto(origin+'/login')
 await page.getByLabel('Username or email',{exact:true}).fill('qa-hotel-controller')
 await page.getByLabel('Password',{exact:true}).fill(process.env.AXIS_BROWSER_CI_PASSWORD)
 const [session]=await Promise.all([
  page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),
  page.getByRole('button',{name:'LOGIN',exact:true}).click(),
 ])
 assert.equal(session.status(),200)
 await chip().filter({hasText:'Hotel'}).waitFor()
 const [supplier,workflow]=await openCentre()
 assert.equal(supplier.summary.issued_orders,2)
 assert.equal(Number(supplier.price_changes.find(row=>row.item_name==='Synthetic procurement article')?.change_pct),100)
 assert.equal(Number(supplier.quote_variances.find(row=>row.item_name==='Synthetic procurement article'&&Number(row.change_pct)===25)?.change_pct),25)
 assert.equal(Number(workflow.spend.by_currency.find(row=>row.currency==='UGX')?.amount),24000)
 assert.ok(workflow.bottlenecks.length>0)
 await page.getByRole('region',{name:'Supplier performance',exact:true}).getByText('Synthetic procurement supplier',{exact:true}).first().waitFor()
 for(const name of ['Price variance','Current bottlenecks','Purchasing commitments'])await page.getByRole('region',{name,exact:true}).waitFor()
 await page.screenshot({path:'visual-artifacts/real-procurement-intelligence-hotel.png',fullPage:true})
 // Test a 30% advisory threshold without modifying any purchasing records.
 await page.getByLabel('Price increase threshold (%)',{exact:true}).fill('30')
 const updated=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/reports/procurement-intelligence/suppliers/'&&new URL(r.url()).searchParams.get('threshold_pct')==='30')
 await page.getByRole('button',{name:'Apply filters',exact:true}).click()
 const filtered=await (await updated).json()
 const quote=filtered.quote_variances.find(row=>Number(row.change_pct)===25)
 assert.equal(quote.flagged,false)
 // Actual linked-user workspace switch: neither source nor rendered table may show hotel's supplier evidence.
 await chip().click()
 await page.getByRole('option',{name:/Supermarket/}).click()
 await chip().filter({hasText:'Supermarket'}).waitFor()
 await page.goto(origin+'/')
 await chip().filter({hasText:'Supermarket'}).waitFor()
 const [retailSupplier,retailWorkflow]=await openCentre()
 assert.equal(retailSupplier.summary.issued_orders,0)
 assert.equal(retailSupplier.suppliers.length,0)
 assert.equal(retailWorkflow.spend.by_currency.length,0)
 assert.equal(retailWorkflow.bottlenecks.length,0)
 await page.getByRole('region',{name:'Supplier performance',exact:true}).waitFor()
 assert.equal(await page.getByRole('region',{name:'Supplier performance',exact:true}).getByText('Synthetic procurement supplier',{exact:true}).count(),0)
 await page.emulateMedia({reducedMotion:'reduce'})
 await page.setViewportSize({width:390,height:844})
 await page.waitForFunction(()=>document.querySelector('.neo-app-main')?.getBoundingClientRect().left<=2)
 await page.screenshot({path:'visual-artifacts/real-procurement-intelligence-market-mobile.png',fullPage:true})
 assert.deepEqual(mutations,[],'Intelligence centre must not create or edit purchasing records')
 assert.deepEqual(failures,[],'No unexpected server errors in genuine browser session')
 console.log('Real browser procurement intelligence: authenticated supplier and spend metrics, advisory threshold, cross-workspace isolation and no transaction mutation passed.')
} catch(error){
 await page.screenshot({path:'visual-artifacts/real-procurement-intelligence-failure.png',fullPage:true}).catch(()=>{})
 throw error
} finally {
 await context.close()
 await browser.close()
}
