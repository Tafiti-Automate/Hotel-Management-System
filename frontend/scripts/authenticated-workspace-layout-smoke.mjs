// Fresh role sessions: catch missing CSS on direct access, not only after another role's screen loads.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'

const browser = await chromium.launch({ headless: true })
const out = 'visual-artifacts'
await mkdir(out, { recursive: true })
const branch = { id: 'qa-property', name: 'QA Property' }
const rooms = Array.from({length:15}, (_, i) => ({
  id: 'room-'+(101+i), branch: branch.id, number: String(101+i), floor: '1',
  status: i===0 ? 'occupied' : 'vacant', housekeeping_status: i===1 ? 'dirty' : 'inspected', is_active: true
}))
const guest = { id:'qa-guest', name:'Synthetic QA Guest', branch:branch.id }
const dateParts=new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date())
const localDate=['year','month','day'].map(k=>dateParts.find(p=>p.type===k).value).join('-')
const tomorrow=new Date(Date.parse(localDate+'T12:00:00Z')+86400000).toISOString().slice(0,10)
const reservation = { id:'qa-reservation', branch:branch.id, reference:'QA-RES-001', customer:guest.id, room:rooms[2].id, status:'reserved', arrival_date:localDate, departure_date:tomorrow }
const item = { id:'qa-article', name:'Paper napkins 100 pack', sku:'QA-NAPKINS', is_active:true }
const order = { id:'qa-lpo', branch:branch.id, lpo_number:'QA-LPO-001', supplier:'qa-supplier', expected_date:'2026-12-28', status:'issued' }
const orderLine = { id:'qa-line', purchase_order:order.id, item:item.id, item_name:item.name, item_sku:item.sku, approved_quantity:'12', outstanding_quantity:'12', has_outstanding:true }
const widths = [{width:1440,height:900,label:'desktop'}, {width:820,height:1000,label:'tablet'}, {width:390,height:844,label:'mobile'}]

async function session(role,permissions,viewport,run) {
 const user = {id:'qa-layout-'+role,username:'qa-layout',name:'QA '+role,role,branch_id:branch.id,branch_name:branch.name,employee_id:'qa-employee',is_staff:true,is_superuser:false,permissions}
 const ctx = await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
 try {
  await ctx.addInitScript(({user})=>{
   localStorage.setItem('hms_user',JSON.stringify(user))
   localStorage.setItem('hms_token','q'.repeat(40))
   localStorage.setItem('hms_last_activity',String(Date.now()))
  }, {user})
  const page = await ctx.newPage()
  const mutations=[]
  const requested=[]
  await page.route('**/api/**',async route=>{
   const req=route.request(), path=new URL(req.url()).pathname.replace(/\/$/,'')
   requested.push(req.method()+' '+path)
   if(!['GET','HEAD','OPTIONS'].includes(req.method()) && !path.endsWith('/api/session'))mutations.push(path)
   let payload=[]
   if(path.endsWith('/auth/me'))payload=user
   else if(path.endsWith('/api/session'))payload={authenticated:true}
   else if(path.endsWith('/branches'))payload=[branch]
   else if(path.endsWith('/purchase-orders'))payload=[order]
   else if(path.endsWith('/purchase-order-items'))payload=[orderLine]
   else if(path.endsWith('/items'))payload=[item]
   else if(path.endsWith('/suppliers'))payload=[{id:'qa-supplier',name:'QA Supplier'}]
   else if(path.endsWith('/hospitality-rooms'))payload=rooms
   else if(path.endsWith('/hospitality-reservations'))payload=[reservation]
   else if(path.endsWith('/hospitality-guests'))payload=[guest]
   await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
  })
  try {await run(page,mutations)} catch(error){
   console.error('Workspace layout failure',role,viewport.label,new URL(page.url()).pathname,JSON.stringify(requested), (await page.locator('body').innerText().catch(()=>'' )).slice(0,3500))
   await page.screenshot({path:out+'/layout-failure-'+role.toLowerCase().replaceAll(' ','-')+'-'+viewport.label+'.png',fullPage:true}).catch(()=>{})
   throw error
  }
 } finally{await ctx.close()}
}
async function navigate(page,route){
 await page.locator('.neo-workspace').waitFor()
 if(await page.locator('.neo-workspace').getAttribute('data-route')===route)return
 const menu=page.getByRole('button',{name:'Open navigation',exact:true})
 if(await menu.isVisible())await menu.click()
 await page.locator('.neo-sidebar .neo-nav-item[data-route="'+route+'"]').click()
 await page.locator('.neo-workspace[data-route="'+route+'"]').waitFor()
}
async function fit(page,label) {
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),label+' must fit the viewport')
 assert.ok(await page.locator('.neo-workspace').evaluate(el=>el.scrollWidth<=el.clientWidth+2),label+' must not need horizontal workspace scrolling')
 const main=await page.locator('.neo-app-main').boundingBox()
 assert.ok(main&&main.width>200,label+' has usable workspace width')
}
async function stacked(locator) {
 return locator.evaluate(el=>{
  const [label,value]=el.children
  const a=label.getBoundingClientRect(),b=value.getBoundingClientRect()
  return b.top>=a.bottom-1 && b.width>40
 })
}
try {
 for(const viewport of widths){
  await session('Receiving Clerk',['procurement.view_purchaseorder','procurement.view_purchaseorderitem','procurement.view_purchaserequisition','procurement.view_goodsreceiptnote','procurement.add_goodsreceiptnote','inventory.view_item','vendors.view_supplier'],viewport,async(page,mutations)=>{
   await page.goto('http://127.0.0.1:3000/')
   await navigate(page,'workflow-procure')
   await page.getByRole('button',{name:'Review & receive'}).click()
   const detail=page.locator('.ds-receiving-detail')
   await detail.waitFor()
   assert.equal(await detail.locator('.ds-form-grid').evaluate(el=>getComputedStyle(el).display),'grid','shared receiving form styles loaded in a fresh role session')
   assert.ok(await stacked(detail.locator('.ds-read').first()),'Receiving mode and value are vertically separated')
   assert.ok(await detail.locator('.ds-form-grid > label').first().evaluate(el=>{
    const field=el.querySelector('input');const b=field.getBoundingClientRect(),a=el.getBoundingClientRect()
    return b.top>a.top+10&&b.width>=a.width-3
   }),'Invoice reference is full width below label')
   const region=detail.getByRole('region',{name:'Physical count and inspection lines'})
   assert.equal((await region.locator('tbody tr').first().locator('td').nth(1).innerText()).trim(),'***','Blind count remains concealed')
   assert.ok(await region.evaluate(el=>el.getBoundingClientRect().right<=innerWidth+2),'Wide count table is contained, not page overflow')
   const generate=detail.getByRole('button',{name:'Generate GRN'})
   assert.equal(await generate.isDisabled(),true)
   await detail.screenshot({path:out+'/fresh-receiving-'+viewport.label+'.png',animations:'disabled'})
   await fit(page,'Receiving '+viewport.label)
   await detail.getByLabel('Supplier invoice (if supplied)').fill('QA-INVOICE-001')
   await detail.getByLabel('Counted quantity for Paper napkins 100 pack').fill('2')
   assert.equal(await generate.isEnabled(),true,'Valid inputs allow confirmation')
   await generate.click()
   await page.getByRole('alertdialog',{name:'Save and lock your blind count?'}).getByRole('button',{name:'Cancel',exact:true}).click()
   assert.equal(mutations.length,0,'Closing a styled confirmation never submits a receipt')
  })
  for(const role of ['Reservations Agent','Front Office Manager']){
   await session(role,['hospitality.view_reservation','hospitality.view_room','hospitality.view_roomtype','hospitality.view_customer','hospitality.view_propertyguest','hospitality.add_reservation','hospitality.change_reservation','hospitality.view_guestfolio'],viewport,async(page,mutations)=>{
    await page.goto('http://127.0.0.1:3000/')
    await navigate(page,'front-desk-reservations')
    const register=page.locator('.axis-reservation-register')
    await register.getByText(reservation.reference,{exact:true}).waitFor()
    assert.equal(await page.locator('.axis-room-tile').count(),15)
    assert.equal(await register.getByText(guest.name,{exact:true}).count(),1)
    const toolbar=register.locator('.axis-reception-filters')
    assert.equal(await toolbar.evaluate(el=>getComputedStyle(el).display),'grid')
    const boxes=await toolbar.locator('label').evaluateAll(els=>els.map(el=>{const r=el.getBoundingClientRect();return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:r.width}}))
    assert.ok(boxes.every(box=>box.width>=120&&box.right<=viewport.width+2),'Reservation filters have usable widths')
    assert.equal(boxes.length,1,'Search remains as the single text filter; statuses are workflow tabs')
    const tabs=register.getByRole('group',{name:'Reservation workflow'})
    assert.equal(await tabs.getByRole('button').count(),6,'All six workflow views are always reachable')
    await tabs.getByRole('button',{name:/Missed arrivals/}).click()
    await register.getByText('No reservations match this view.',{exact:false}).waitFor()
    const tabBoxes=await tabs.getByRole('button').evaluateAll(els=>els.map(el=>{const r=el.getBoundingClientRect();return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:r.width}}))
    assert.ok(tabBoxes.every(box=>box.width>=70&&box.right<=viewport.width+2&&box.left>=-2),'Workflow tabs wrap inside the viewport')
    if(viewport.width===1440)assert.ok(tabBoxes.every(box=>Math.abs(box.top-tabBoxes[0].top)<5),'Desktop workflow tabs fit one row')
    if(viewport.width===390)assert.ok(tabBoxes.some(box=>box.top>=tabBoxes[0].bottom),'Mobile workflow tabs wrap rather than overflow')
    await tabs.getByRole('button',{name:/All history/}).click()
    await register.getByText(reservation.reference,{exact:true}).waitFor()
    await tabs.getByRole('button',{name:/Arrivals today/}).click()
    await register.getByText(reservation.reference,{exact:true}).waitFor()
    await fit(page,role+' '+viewport.label)
    await page.screenshot({path:out+'/fresh-'+role.toLowerCase().replaceAll(' ','-')+'-'+viewport.label+'.png',fullPage:true,animations:'disabled'})
    await register.getByLabel('Find reservation').fill('no match')
    await register.getByText('No reservations match this view.',{exact:false}).waitFor()
    await register.getByLabel('Find reservation').fill(guest.name)
    await register.getByText(reservation.reference,{exact:true}).waitFor()
    if(role==='Front Office Manager'){
     await register.getByRole('button',{name:'Check in',exact:true}).click()
     await page.getByRole('alertdialog',{name:'Confirm check-in'}).getByRole('button',{name:'Cancel',exact:true}).click()
    }
    assert.equal(mutations.length,0,'Read, filter and cancel do not write to the backend')
    // The document header is outside the sole vertical workspace scrollport.
    const header=page.locator('.neo-header')
    const before=await header.boundingBox()
    const scrolled=await page.locator('.neo-workspace').evaluate(async el=>{
     el.scrollTop=el.scrollHeight
     await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
     return {top:el.scrollTop,height:el.scrollHeight,client:el.clientHeight}
    })
    assert.ok(scrolled.height>scrolled.client && scrolled.top>0,'Populated reservation workspace actually scrolls')
    const after=await header.boundingBox()
    assert.ok(after.y>=-2 && Math.abs(after.y-before.y)<=2,'Header stays at the top when scrolling')
   })
  }
 }
 console.log('Fresh-session receiving and front-office layout checks passed.')
} finally{await browser.close()}
