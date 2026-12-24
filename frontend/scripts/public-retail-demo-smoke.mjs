import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
const browser=await chromium.launch({headless:true})
try{
 const context=await browser.newContext({viewport:{width:1440,height:900}})
 const page=await context.newPage()
 const apiRequests=[]
 page.on('request',r=>{if(new URL(r.url()).pathname.startsWith('/api/'))apiRequests.push(r.url())})
 await page.goto('http://127.0.0.1:3000/retail-demo')
 await page.getByRole('heading',{name:'Cashier workspace'}).waitFor()
 assert.equal(await page.locator('.adr-top').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(54, 81, 75)','Training workspace follows shared green identity')
 await page.getByRole('button',{name:'Open demo till'}).click()
 await page.getByLabel('Scan barcode or search').fill('10000001')
 await page.getByLabel('Scan barcode or search').press('Enter')
 await page.getByLabel('Fictional cash received').fill('5000')
 await page.getByRole('button',{name:/Simulate cash payment/}).click()
 await page.getByText('Training receipt TRAINING-0001').waitFor()
 assert.match(await page.locator('.adr-receipt').innerText(),/UGX 500/)
 assert.equal(apiRequests.length,0,'Public demo must never call operational APIs')
 await fs.mkdir('visual-artifacts',{recursive:true})
 await page.screenshot({path:'visual-artifacts/public-retail-demo.png',fullPage:true})
 await page.setViewportSize({width:390,height:844})
 assert.equal(await page.evaluate(()=>document.querySelector('.axis-public-retail').scrollWidth<=390),true)
 await page.screenshot({path:'visual-artifacts/public-retail-demo-mobile.png',fullPage:true})
 await page.reload()
 await page.getByRole('button',{name:'Open demo till'}).waitFor()
 assert.equal(await page.locator('.adr-receipt').count(),0)
 assert.equal(apiRequests.length,0)
 await page.goto('http://127.0.0.1:3000/login')
 await page.getByRole('button',{name:'LOGIN',exact:true}).waitFor()
 assert.equal(await page.getByRole('link',{name:/Explore supermarket demo/}).count(),0,'Training must not be advertised as the staff workspace')
 console.log('Public retail demo: browser sale, no API calls, mobile layout, reload reset and separation from staff login verified.')
}finally{await browser.close()}
