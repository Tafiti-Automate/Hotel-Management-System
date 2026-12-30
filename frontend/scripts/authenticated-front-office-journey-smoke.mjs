// Real UI -> Next proxy -> Django -> disposable database. No API mocks.
// Gate the critical guest registration, reservation persistence and check-in journey.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
if(process.env.AXIS_DISPOSABLE_BROWSER_CI!=='1'||!process.env.AXIS_BROWSER_CI_PASSWORD)throw new Error('Disposable browser CI only')
const origin='http://localhost:3000'
const password=process.env.AXIS_BROWSER_CI_PASSWORD
const guestName='Zulu Front Office Acceptance Guest'
const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date())
const day=['year','month','day'].map(k=>today.find(p=>p.type===k).value).join('-')
const tomorrow=new Date(Date.parse(day+'T12:00:00Z')+86400000).toISOString().slice(0,10)
const browser=await chromium.launch({headless:true,timeout:30000})
const errors=[]
await mkdir('visual-artifacts',{recursive:true})
async function login(username){
 const context=await browser.newContext({viewport:{width:1400,height:900}})
 const page=await context.newPage()
 page.setDefaultTimeout(30000)
 page.on('pageerror',e=>errors.push(String(e)))
 page.on('response',r=>{if(r.url().startsWith(origin+'/api/')&&r.status()>=500)errors.push(new URL(r.url()).pathname+' '+r.status())})
 await page.goto(origin+'/login')
 await page.getByLabel('Username or email',{exact:true}).fill(username)
 await page.getByLabel('Password',{exact:true}).fill(password)
 const [session]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),page.getByRole('button',{name:'LOGIN',exact:true}).click()])
 assert.equal(session.status(),200,'The browser session must be authenticated.')
 console.log('Authenticated '+username)
 await page.getByRole('button',{name:'Operating workspace'}).filter({hasText:'Hotel'}).waitFor()
 return {context,page}
}
async function desk(page){
 const button=page.getByRole('button',{name:'+ New Reservation',exact:true})
 if(!(await button.isVisible())){
  await page.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')))
  await page.locator('.neo-sidebar .neo-nav-item[data-route="front-desk-reservations"]').click()
 }
 await button.waitFor()
}
const post=(page,path)=>page.waitForResponse(r=>new URL(r.url()).pathname===path&&r.request().method()==='POST')
let current
try{
 console.log('Front office acceptance: register guest beyond the legacy shortlist')
 current=await login('qa-hotel-reservations')
 const agent=current.page
 await desk(agent)
 console.log('Reservations Desk loaded')
 await agent.getByRole('button',{name:'+ New Reservation',exact:true}).click()
 const draft=agent.getByRole('dialog',{name:'New reservation',exact:true})
 await draft.getByLabel('Arrival date',{exact:true}).fill(day)
 await draft.getByLabel('Departure date',{exact:true}).fill(tomorrow)
 await draft.getByRole('button',{name:'Check availability',exact:true}).click()
 await draft.getByRole('button',{name:'Room QA-FO-01',exact:true}).click()
 assert.equal(await draft.getByRole('combobox',{name:'Available room',exact:true}).locator('option:checked').textContent(),'Room QA-FO-01')
 console.log('Verified available room selected')
 await draft.getByRole('button',{name:'+ Register guest',exact:true}).click()
 await draft.getByLabel('Guest name',{exact:true}).fill(guestName)
 await draft.getByLabel('Contact number',{exact:true}).fill('+256700123456')
 const [registered]=await Promise.all([post(agent,'/api/v1/hospitality-guests/register/'),draft.getByRole('button',{name:'Register guest',exact:true}).click()])
 if(registered.status()!==201)assert.equal(registered.status(),201,await registered.text())
 const guest=await registered.json()
 console.log('Guest registration returned HTTP 201')
 assert.equal(guest.name,guestName)
 await draft.getByText('Guest registered to your property.',{exact:false}).waitFor()
 assert.equal(await draft.getByLabel('Property guest',{exact:true}).inputValue(),guest.id)
 assert.match(await draft.getByLabel('Property guest',{exact:true}).locator('option:checked').textContent(),/Zulu Front Office Acceptance Guest/)
 // Search the persisted register, not merely the component's selected option.
 await draft.getByLabel('Find guest by name, phone or email').fill(guestName)
 const [searched]=await Promise.all([agent.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/hospitality-guest-lifecycle/'&&new URL(r.url()).searchParams.get('q')===guestName),draft.getByRole('button',{name:'Search',exact:true}).click()])
 assert.equal(searched.status(),200)
 const directory=await searched.json()
 console.log('Directory search returned HTTP 200')
 assert.equal(directory.count,1)
 assert.equal(directory.results[0].id,guest.id)
 await draft.getByRole('combobox',{name:'Approved room rate',exact:true}).selectOption({label:'Acceptance Fixed Rate · UGX 118,000 / night'})
 await draft.getByLabel('Guest agreement evidence',{exact:true}).fill('Guest accepted the quoted fixed room rate.')
 const [saved]=await Promise.all([post(agent,'/api/v1/hospitality-reservations/'),draft.getByRole('button',{name:'Save reservation',exact:true}).click()])
 if(saved.status()!==201)assert.equal(saved.status(),201,await saved.text())
 const booking=await saved.json()
 console.log('Reservation returned HTTP 201')
 assert.equal(booking.customer,guest.id)
 assert.equal(booking.guest_registered,true)
 assert.equal(booking.guest_name,guestName)
 assert.equal(booking.has_agreement,true)
 await draft.waitFor({state:'hidden'})
 const register=agent.getByRole('region',{name:'Reservation register table'})
 await register.getByText(guestName,{exact:true}).waitFor()
 await agent.screenshot({path:'visual-artifacts/real-front-office-reservation.png',fullPage:true})
 await agent.reload()
 await desk(agent)
 await register.getByText(guestName,{exact:true}).waitFor()
 await current.context.close();current=undefined

 console.log('Front office acceptance: receptionist recovers saved booking and checks guest in')
 current=await login('qa-hotel-reception')
 const reception=current.page
 await desk(reception)
 const table=reception.getByRole('region',{name:'Reservation register table'})
 await table.getByRole('button',{name:booking.reference,exact:true}).click()
 const review=reception.getByRole('dialog',{name:'Reservation details',exact:true})
 await review.getByText(guestName,{exact:true}).waitFor()
 const checkin=review.getByRole('button',{name:'Check in',exact:true})
 assert.ok(await checkin.isEnabled(),'Guest beyond the shortlist must remain eligible for check-in')
 await checkin.click()
 const [checked]=await Promise.all([post(reception,'/api/v1/hospitality-reservations/'+booking.id+'/check-in/'),reception.locator('dialog.axis-system-dialog[open]').getByRole('button',{name:'Confirm',exact:true}).click()])
 if(checked.status()!==200)assert.equal(checked.status(),200,await checked.text())
 const stay=await checked.json()
 assert.equal(stay.status,'checked_in')
 assert.equal(stay.guest_registered,true)
 assert.equal(stay.customer,guest.id)
 assert.ok(stay.folio_id,'Check-in must create a persisted guest folio')
 await review.getByText('Guest checked in;',{exact:false}).waitFor()
 await review.getByText('checked in',{exact:true}).waitFor()
 await reception.screenshot({path:'visual-artifacts/real-front-office-checked-in.png',fullPage:true})
 assert.deepEqual(errors,[])
 console.log('Real authenticated guest registration, directory search, priced reservation, reload, check-in and folio passed.')
}catch(error){
 if(current){await current.page.screenshot({path:'visual-artifacts/real-front-office-failure.png',fullPage:true}).catch(()=>{})}
 throw error
}finally{
 if(current)await current.context.close()
 await browser.close()
}
