// Isolated synthetic browser checks. Never connect to real hotel records.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {createRequire} from 'node:module'
const require=createRequire(import.meta.url),axePath=require.resolve('axe-core/axe.min.js')
const base='http://127.0.0.1:3000',out='visual-artifacts',evidence=[]
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true})
const booking={branch:{id:'qa-property',name:'Test Property'},capabilities:{configure_rates:false,manage_corporate:true,book:true,check_in:true,cancel_group:true},room_types:[{id:'rt1',name:'Deluxe'}],rooms:[{id:'r1',number:'101',room_type:'rt1',capacity:2,status:'vacant'}],guests:[{id:'g1',name:'Synthetic Guest'}],corporates:[{id:'co1',code:'QA',name:'Synthetic Company',active:true}],plans:[{id:'p1',code:'FLEX',name:'Flexible Deluxe',room_type:'rt1',corporate_id:null,active:true,inclusions:'Breakfast',segments:[{id:'s1',valid_from:'2026-12-24',valid_to:'2027-01-24',gross:'118000',tax_rate:'18'}]}],groups:[]}
const quote={fingerprint:'synthetic-fingerprint',total:'118000.00',net:'100000.00',tax:'18000.00',rooms:[{room:'101',guest:'Synthetic Guest',plan:'Flexible Deluxe',nights:[{night:'2026-12-24',gross:'118000.00',net:'100000.00',tax:'18000.00'}]}]}
const billingList={folios:[{id:'f1',name:'RES-001 · Synthetic Guest',room:'101',status:'open'}],capabilities:{write:true}}
const billingDetail={folio:{id:'f1',name:'Synthetic Guest'},capabilities:{write:true},windows:[{id:'w1',kind:'guest',name:'Guest window',gross:'0',pending_settlement:'0',posted_settlement:'0',balance:'0',allocations:[]},{id:'w2',kind:'company',name:'Company window',reference:'QA contract',gross:'0',pending_settlement:'0',posted_settlement:'0',balance:'0',allocations:[]}],unallocated_charges:[{id:'ch1',kind:'night',label:'Accommodation 24 Dec',gross:'118000',balance:'118000',status:'posted',can_route:true}],notice:'Synthetic original folio; no credit.'}
const day={business_date:'2026-12-23',next_audit_date:'2026-12-23',last_closed_date:'2026-12-22',calendar_date:'2026-12-24',status:'open',readiness:{can_submit:false,blockers:['Pending accommodation journals']},nightly_charges:{rows:[{reservation_id:'res1',reservation:'RES-001',room:'101',night:'2026-12-23',gross:'118000.00',net:'100000.00',tax:'18000.00',status:'eligible',reason:''}],eligible_count:1,draft_count:0,approved_count:0,posted_count:0,blocked_count:0,blockers:[],eligible_gross:'118000.00'},can_prepare:true,notice:'Audit preparation only. No automatic posting.',fingerprint:'synthetic-day-fingerprint'}
async function navigate(page,label,path){
 const item=page.getByRole('button',{name:label,exact:true}).first()
 // Off-canvas mobile navigation is CSS-visible but translated outside the viewport.
 // Open it through the real menu control before trying to click an item.
 const menu=page.getByRole('button',{name:'Open navigation',exact:true})
 if(await menu.isVisible())await menu.click()
 const search=page.getByRole('searchbox',{name:'Find a menu'})
 if(await search.isVisible()){
  await search.fill(label)
  assert.ok(await item.isVisible(),'menu search exposes permitted matching items')
 }
 await item.click()
 await page.waitForURL(url=>url.pathname===path)
}
async function evidenceFor(page,label){
 await page.locator('.pms-panel').first().waitFor()
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),label+' must not overflow the viewport')
 assert.equal(await page.locator('.neo-sidebar [data-icon-unmapped]').count(),0,label+' navigation has no unmapped icon')
 await page.screenshot({path:out+'/'+label+'.png',fullPage:true,animations:'disabled'})
 await page.addScriptTag({path:axePath})
 const a=await page.evaluate(async()=>{const result=await window.axe.run(document.querySelector('.pms-extension'),{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});return result.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.length}))})
 assert.equal(a.filter(v=>v.impact==='critical').length,0,label+' has no critical Axe findings')
 if(await page.evaluate(()=>innerWidth<=640)){
  const labelled=page.locator('.pms-table td[data-label]')
  if(await labelled.count()){assert.equal(await labelled.first().evaluate(el=>getComputedStyle(el).display),'grid');assert.ok(await labelled.first().getAttribute('data-label'))}
 }
 evidence.push({label,width:await page.evaluate(()=>innerWidth),overflow:false,axe:a})
 console.log('PMS GUI',label,JSON.stringify(evidence.at(-1)))
}
try{
 for(const viewport of [{width:1440,height:900,label:'desktop'},{width:390,height:844,label:'mobile'}]){
  for(const role of ['Front Office Manager','Financial Manager']){
   const ctx=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
   try{
    const user={id:'qa-'+role,name:'Synthetic '+role,username:'qa-'+role,role,branch_id:'qa-property',branch_name:'Test Property',is_staff:true,is_superuser:false,permissions:['hospitality.view_reservation','hospitality.view_room','hospitality.view_roomtype','hospitality.view_propertyguest','hospitality.view_guestfolio','finance.view_supplierinvoice']}
    await ctx.addInitScript(({user})=>{localStorage.setItem('hms_user',JSON.stringify(user));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))},{user})
    const page=await ctx.newPage();let calls=[]
    await page.route('**/api/**',async route=>{
      const url=new URL(route.request().url()),path=url.pathname.replace(/\/$/,'')
      let payload=path.endsWith('/auth/me')?user:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'Test Property'}]:[]
      if(path.endsWith('/hospitality-guest-lifecycle'))payload={results:booking.guests,count:1,page:1,pages:1}
      else if(path.endsWith('/hospitality-booking-centre')){if(route.request().method()==='POST'){const body=route.request().postDataJSON();calls.push(body);payload=body.action==='quote'?quote:{id:'new-group'}}else payload={...booking,capabilities:{...booking.capabilities,configure_rates:role==='Financial Manager',book:role==='Front Office Manager'}}}
      if(path.endsWith('/hospitality-folio-windows')){if(route.request().method()==='POST'){calls.push(route.request().postDataJSON());payload={id:'route1'}}else payload=url.searchParams.has('folio')?billingDetail:billingList}
      if(path.endsWith('/hospitality-front-office-day-close')){if(route.request().method()==='POST'){calls.push(route.request().postDataJSON());payload={created:1,preview:day}}else payload=day}
      if(path.endsWith('/hospitality-accommodation-billing'))payload={folios:[]}
      await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
    })
    await page.goto(base)
    await page.locator('.neo-workspace').waitFor()
    if(role==='Front Office Manager'){
     await navigate(page,'Reservations & Rates','/front-desk/reservations-rates')
     await page.getByRole('heading',{name:'Reservations & Rates'}).waitFor()
     await page.getByRole('heading',{name:'New reservation group'}).waitFor()
     await page.screenshot({path:out+'/pms-booking-before-'+viewport.label+'.png',fullPage:true,animations:'disabled'})
     await page.getByRole('combobox',{name:'Room 1',exact:true}).selectOption('r1')
     await page.getByRole('combobox',{name:'Guest 1',exact:true}).selectOption('g1')
     await page.getByRole('combobox',{name:'Rate plan 1',exact:true}).selectOption('p1')
     await page.getByRole('button',{name:'Calculate quote'}).click()
     await page.getByText('Total contracted room amount',{exact:true}).waitFor()
     assert.equal(calls[0].action,'quote');assert.equal(calls[0].rooms[0].room_id,'r1')
     assert.equal(await page.getByRole('combobox',{name:'Room 1',exact:true}).count(),0,'Booking inputs are replaced by compact review')
     await page.getByRole('button',{name:'Edit dates & rooms'}).click()
     assert.equal(await page.getByRole('combobox',{name:'Room 1',exact:true}).inputValue(),'r1','Editing preserves the selected room')
     await page.getByRole('button',{name:'Calculate quote'}).click()
     await page.getByRole('heading',{name:'Review quotation'}).waitFor()
     await page.getByLabel('Group name',{exact:true}).fill('Synthetic retreat')
     await page.getByLabel('Booking authority / reference',{exact:true}).fill('Written fictional booking authority')
     await evidenceFor(page,'pms-group-quote-'+viewport.label)
     await page.getByRole('button',{name:'Confirm all rooms'}).click()
     await page.getByRole('status').filter({hasText:'Group reservations confirmed'}).waitFor()
     assert.equal(calls.at(-1).action,'book-group');assert.equal(calls.at(-1).quote_fingerprint,quote.fingerprint)
     await page.getByRole('button',{name:'Corporate profiles',exact:true}).click()
     await page.getByRole('heading',{name:'Corporate profiles'}).waitFor()
     assert.equal(await page.getByRole('button',{name:'Save company'}).count(),0)
     await page.getByRole('button',{name:'+ Add corporate profile',exact:true}).click()
     await page.getByRole('button',{name:'Save company'}).waitFor()
     await evidenceFor(page,'pms-corporate-'+viewport.label)
    }else{
     await navigate(page,'Reservations & Rates','/front-desk/reservations-rates')
     await page.getByRole('heading',{name:'Reservations & Rates'}).waitFor()
     await page.getByRole('button',{name:'Rate plans',exact:true}).click()
     await page.getByRole('heading',{name:'Rate plans & packages'}).waitFor()
     assert.equal(await page.getByRole('button',{name:'Publish rate plan'}).count(),0)
     await page.getByRole('button',{name:'+ Add rate plan',exact:true}).click()
     await page.getByRole('button',{name:'Publish rate plan'}).waitFor()
     await evidenceFor(page,'pms-rates-'+viewport.label)
     await navigate(page,'Billing Windows','/front-desk/billing-windows')
     await page.getByRole('heading',{name:'Guest & Company Billing Windows'}).waitFor()
     await page.getByRole('combobox',{name:'Guest folio',exact:true}).selectOption('f1')
     await page.getByRole('heading',{name:'Independent payer statements'}).waitFor()
     assert.equal(await page.getByRole('combobox',{name:'Posted charge to route',exact:true}).count(),0)
     await evidenceFor(page,'pms-payer-windows-'+viewport.label)
     await page.getByRole('button',{name:'Continue to charge routing'}).click()
     await page.getByRole('combobox',{name:'Posted charge to route',exact:true}).selectOption('ch1')
     await page.getByLabel('Guest window (guest)',{exact:true}).fill('18000')
     await page.getByLabel('Company window (company)',{exact:true}).fill('100000')
     await page.getByLabel('Routing evidence',{exact:true}).fill('Written synthetic authority')
     await evidenceFor(page,'pms-split-folio-'+viewport.label)
     await page.getByRole('button',{name:'Confirm allocation'}).click()
     await page.getByRole('status').filter({hasText:'Charge allocated exactly'}).waitFor()
     assert.equal(calls.at(-1).action,'route_charge');assert.equal(calls.at(-1).allocations.length,2)
     await page.getByRole('button',{name:'Continue to settlement'}).click()
     await page.getByRole('heading',{name:'Prepare a verified settlement'}).waitFor()
     assert.equal(await page.getByRole('heading',{name:'Route a posted charge'}).count(),0)
     await evidenceFor(page,'pms-settlement-'+viewport.label)
     await navigate(page,'Night Audit Preparation','/front-desk/night-preparation')
     await page.getByRole('heading',{name:'Night Audit Preparation'}).waitFor()
     await page.getByText('Eligible to prepare',{exact:true}).waitFor()
     await evidenceFor(page,'pms-night-preparation-'+viewport.label)
     await page.getByRole('button',{name:'Prepare eligible drafts'}).click()
     await page.locator('dialog.axis-system-dialog[open]').getByRole('button',{name:'Confirm',exact:true}).click()
     await page.getByRole('status').filter({hasText:'Nightly drafts prepared'}).waitFor()
     assert.equal(calls.at(-1).action,'prepare')
    }
   }catch(error){const pages=ctx.pages();if(pages.length){const failed=pages[0];await failed.screenshot({path:out+'/pms-error-'+role.replaceAll(' ','-')+'-'+viewport.label+'.png',fullPage:true}).catch(()=>{});console.log('PMS browser failure page',failed.url(),(await failed.locator('body').innerText().catch(()=>'' )).slice(0,5000))}throw error}finally{await ctx.close()}
  }
 }
}finally{await writeFile(out+'/front-office-extension-evidence.json',JSON.stringify({environment:'Synthetic mocked APIs, isolated chromium',evidence},null,2));await browser.close()}
