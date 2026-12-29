// Actual authenticated lifecycle in the disposable role-layout database.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
if(process.env.AXIS_DISPOSABLE_BROWSER_CI!=='1'||!process.env.AXIS_BROWSER_CI_PASSWORD)throw Error('Disposable browser CI only')
const origin='http://localhost:3000',password=process.env.AXIS_BROWSER_CI_PASSWORD
const browser=await chromium.launch({headless:true,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}:{})})
await mkdir('visual-artifacts',{recursive:true})
let context
async function login(username,viewport){
 context=await browser.newContext({viewport})
 const page=await context.newPage();page.setDefaultTimeout(30000)
 await page.goto(origin+'/login')
 await page.getByLabel('Username or email',{exact:true}).fill(username)
 await page.getByLabel('Password',{exact:true}).fill(password)
 const [auth]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),page.getByRole('button',{name:'LOGIN',exact:true}).click()])
 assert.equal(auth.status(),200)
 return page
}
const date=new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
const tomorrow=new Date(date+'T12:00:00Z');tomorrow.setUTCDate(tomorrow.getUTCDate()+1)
try{
 const page=await login('qa-layout-receptionist',{width:390,height:844})
 page.on('dialog',d=>d.accept())
 await page.getByRole('button',{name:'+ New Reservation',exact:true}).waitFor()
 await page.getByRole('button',{name:'Quick Walk-In',exact:true}).click()
 const modal=page.getByRole('dialog',{name:'Quick walk-in'})
 await modal.getByLabel('Departure date').fill(tomorrow.toISOString().slice(0,10))
 await modal.getByRole('button',{name:'Check availability',exact:true}).click()
 await modal.getByRole('button',{name:'Room 203',exact:true}).click()
 await modal.getByRole('button',{name:'+ Register guest',exact:true}).click()
 await modal.getByLabel('Guest name',{exact:true}).fill('QA Priced walk-in')
 await modal.getByRole('button',{name:'Register guest',exact:true}).click()
 await modal.getByText(/Guest registered to your property/).waitFor()
 await modal.getByLabel('Approved room rate').selectOption({label:'QA Approved room rate · UGX 118,000 / night'})
 await modal.getByLabel('Guest agreement evidence').fill('Guest accepted the approved room rate')
 await page.screenshot({path:'visual-artifacts/real-fo-priced-reservation-mobile.png'})
 const [created]=await Promise.all([page.waitForResponse(r=>/hospitality-reservations\/?$/.test(new URL(r.url()).pathname)&&r.request().method()==='POST'),modal.getByRole('button',{name:'Save reservation',exact:true}).click()])
 assert.equal(created.status(),201,await created.text())
 const reservation=await created.json()
 assert.equal(reservation.has_agreement,true)
 const review=page.getByRole('dialog',{name:'Reservation details'})
 await review.getByText('UGX 118,000 / night',{exact:true}).waitFor()
 const [checkin]=await Promise.all([page.waitForResponse(r=>/hospitality-reservations\/[^/]+\/check-in\/?$/.test(new URL(r.url()).pathname)&&r.request().method()==='POST'),review.getByRole('button',{name:'Check in',exact:true}).click()])
 assert.equal(checkin.status(),200,await checkin.text())
 assert.ok((await checkin.json()).folio_id)
 await review.getByRole('button',{name:'View folio',exact:true}).click()
 const folio=page.getByRole('dialog',{name:/Guest folio/})
 await folio.waitFor()
 assert.ok(await folio.getByRole('button',{name:'Confirm checkout & release room',exact:true}).count()===0)
 await folio.getByRole('button',{name:'Close dialog'}).click()
 await page.getByRole('navigation',{name:'Accommodation billing sections'}).getByRole('button',{name:'Rate plans & agreements'}).click()
 await page.getByText('QA-PENDING-RATE · QA Pending rate guest',{exact:false}).waitFor()
 assert.equal(await page.getByRole('button',{name:'Confirm rate',exact:true}).count(),0)
 await context.close();context=undefined

 const fm=await login('qa-layout-finance',{width:1280,height:900})
 const outage=/hospitality-accommodation-billing\/?$/
 await fm.route(outage,async route=>{
  if(route.request().method()==='GET')await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Synthetic billing outage'})})
  else await route.continue()
 })
 await fm.goto(origin+'/front-desk/accommodation-billing')
 await fm.getByRole('heading',{name:'Billing records unavailable'}).waitFor()
 assert.equal(await fm.getByText('No open folios match.',{exact:true}).count(),0,'Failed read must not be presented as zero folios')
 await fm.unroute(outage)
 await fm.getByRole('button',{name:'Retry billing records',exact:true}).click()
 // Use actual route registry rather than a hard-coded alternative.
 await fm.getByRole('heading',{name:'Accommodation Billing',exact:true,level:1}).waitFor()
 await fm.getByRole('navigation',{name:'Accommodation billing sections'}).getByRole('button',{name:'Rate plans & agreements'}).click()
 const row=fm.getByRole('row').filter({hasText:'QA-PENDING-RATE'})
 await row.getByRole('button',{name:'Confirm rate'}).click()
 const agreement=fm.getByRole('dialog',{name:'Confirm agreed reservation rate'})
 await agreement.getByLabel('Eligible rate plan').selectOption(await agreement.getByLabel('Eligible rate plan').locator('option').filter({hasText:'QA Approved room rate'}).getAttribute('value'))
 await agreement.getByLabel('Booking agreement evidence').fill('Finance verified the agreed room price')
 const [agreed]=await Promise.all([fm.waitForResponse(r=>/hospitality-accommodation-billing\/?$/.test(new URL(r.url()).pathname)&&r.request().method()==='POST'),agreement.getByRole('button',{name:'Confirm agreed rate'}).click()])
 assert.equal(agreed.status(),201,await agreed.text())
 await agreement.waitFor({state:'hidden'})
 await row.getByText('Rate agreed',{exact:true}).waitFor()
 await fm.getByRole('navigation',{name:'Accommodation billing sections'}).getByRole('button',{name:'Guest folios & checkout'}).click()
 await fm.getByRole('heading',{name:'Guest folio balances',exact:true}).waitFor()
 await fm.screenshot({path:'visual-artifacts/real-fo-guided-billing-desktop.png'})
 console.log('Actual approved rate, walk-in booking/check-in/folio, blocked checkout, role-limited and recovered legacy rate verified.')
}finally{if(context)await context.close();await browser.close()}
