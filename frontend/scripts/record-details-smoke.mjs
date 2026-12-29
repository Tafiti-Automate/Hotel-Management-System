// Synthetic authorized data; no production service or record mutation.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const base='http://127.0.0.1:3000'
const browser=await chromium.launch({headless:true,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}:{})})
await mkdir('visual-artifacts',{recursive:true})
const orderId='11111111-1111-4111-8111-111111111111'
const order={id:orderId,reference:'QA-DOCUMENT_001',name:'Synthetic purchase order',status:'submitted',supplier_name:'Synthetic Supplier',total_amount:'180000.00',currency:'UGX',branch:'QA Property',created_at:'2026-12-29T06:00:00Z',updated_at:'2026-12-29T07:00:00Z',password_hash:'DO-NOT-SHOW',items:[{id:'l1',article:'Rice',quantity:10,unit:'kg',unit_price:'12000',total:'120000'}]}
const audit={events:[{action:'submitted',actor:'QA Buyer',created_at:'2026-12-29T07:00:00Z',sequence:1,entry_hash:'qa-verification-evidence'}]}
const articles=[{id:'qa-a0',sku:'QA-ART-001',name:'Synthetic Rice',base_unit_name:'kg',expiry_tracking:true,batch_tracking:false,is_active:true}]
const stores=Array.from({length:30},(_,i)=>({id:'qa-store-'+i,branch:'qa-property',name:'QA Store '+String(i).padStart(2,'0'),is_active:i!==29}))
async function fixture(width){
 const context=await browser.newContext({viewport:{width,height:900},hasTouch:width<500,isMobile:width<500})
 const identity={id:'qa-admin',name:'Synthetic Administrator',username:'qa-admin',role:'System Administrator',employee_id:'qa-employee',branch_id:'qa-property',branch_name:'QA Property',is_staff:true,is_superuser:true,permissions:[]}
 await context.addInitScript(identity=>{localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))},identity)
 const page=await context.newPage()
 let outage=false,auditOutage=false,writes=0
 await page.route('**/api/**',async route=>{
  const url=new URL(route.request().url()),path=url.pathname.replace(/\/$/,'')
  if(!['GET','HEAD','OPTIONS'].includes(route.request().method())&&/\/(purchase-orders|stores)(\/|$)/.test(path))writes++
  const respond=(data,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(data)})
  if(path.endsWith('/global-command-search'))return respond({results:[{id:orderId,kind:'order',reference:order.reference,title:'Purchase order',subtitle:'Synthetic Supplier',status:'submitted'}]})
  if(path.endsWith('/purchase-orders/'+orderId)){
   if(outage)return respond({detail:'Synthetic network failure'},503)
   return respond(order)
  }
  if(path.endsWith('/document-audit/order/'+orderId)){
   await new Promise(resolve=>setTimeout(resolve,650))
   return auditOutage?respond({detail:'Audit not available'},403):respond(audit)
  }
  return respond(path.endsWith('/auth/me')?identity:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'QA Property'}]:path.endsWith('/stores')?stores:path.endsWith('/items')?articles:[])
 })
 await page.goto(base)
 const launcher=page.locator('.neo-module-card').filter({hasText:'Business Operations'})
 await Promise.race([page.locator('.neo-workspace').waitFor(),launcher.waitFor()])
 if(await launcher.isVisible())await launcher.click()
 await page.locator('.neo-workspace').waitFor()
 return {context,page,setOutage:v=>outage=v,setAuditOutage:v=>auditOutage=v,writes:()=>writes}
}
async function openDocument(page){
 const search=page.getByRole('button',{name:'Open global search'})
 if(await search.isVisible())await search.click()
 else await page.keyboard.press('Control+k')
 const palette=page.getByRole('dialog',{name:'Global search'})
 await palette.getByRole('textbox',{name:'Search system'}).fill('QA-DOCUMENT_001')
 await palette.getByRole('button').filter({hasText:'QA-DOCUMENT_001'}).click()
 return page.getByRole('dialog',{name:'Purchase order details'})
}
try{
 for(const width of [1440,390]){
  const f=await fixture(width);const {page}=f
  try{
   const panel=await openDocument(page)
   await panel.getByRole('heading',{name:'Record information'}).waitFor()
   assert.equal(await panel.getByText('DO-NOT-SHOW',{exact:true}).count(),0)
   assert.ok(await panel.getByText('Submitted',{exact:true}).first().isVisible())
   assert.equal(await panel.getByRole('button',{name:'Edit record'}).count(),0)
   const field=panel.getByRole('searchbox',{name:'Find a record field'})
   await field.fill('supplier')
   await panel.getByText('Synthetic Supplier',{exact:true}).waitFor()
   assert.equal(await panel.getByText('Currency',{exact:true}).count(),0)
   await panel.getByRole('button',{name:'Clear field search'}).click()
   await panel.getByRole('tab',{name:/Related records/}).click()
   await panel.getByRole('tabpanel',{name:/Related records/}).getByText('Rice',{exact:true}).waitFor()
   await page.keyboard.press('ArrowRight')
   await panel.getByRole('tabpanel',{name:/Activity/}).getByText('QA Buyer',{exact:false}).waitFor()
   assert.equal(await panel.getByRole('tab',{name:/Activity/}).getAttribute('aria-selected'),'true')
   await panel.getByText('Verification reference',{exact:true}).click()
   await panel.getByText('qa-verification-evidence',{exact:true}).waitFor()
   assert.ok(await panel.evaluate(el=>el.getBoundingClientRect().right<=innerWidth+1&&el.getBoundingClientRect().left>=0))
   await page.screenshot({path:'visual-artifacts/record-detail-activity-'+width+'.png',animations:'disabled'})
   await panel.getByRole('tab',{name:'Overview'}).click()
   await page.screenshot({path:'visual-artifacts/record-detail-overview-'+width+'.png',animations:'disabled'})
   await page.keyboard.press('Escape')
   await panel.waitFor({state:'hidden'})
   assert.equal(f.writes(),0)
  }finally{await f.context.close()}
 }
 const f=await fixture(1440);const {page}=f
 try{
  f.setOutage(true)
  const panel=await openDocument(page)
  await panel.getByRole('heading',{name:'Record unavailable'}).waitFor()
  f.setOutage(false);f.setAuditOutage(true)
  await panel.getByRole('button',{name:'Retry',exact:true}).click()
  await panel.getByRole('tab',{name:/Activity/}).click()
  await panel.getByText('Audit history is unavailable for this record or your role.',{exact:true}).waitFor()
  assert.equal(await panel.getByText('No audit events were returned.',{exact:true}).count(),0)
  await panel.getByRole('button',{name:'Close details'}).click()
  await page.evaluate(()=>{history.pushState({},'','/admin/stores');dispatchEvent(new PopStateEvent('popstate'))})
  await page.locator('.neo-workspace[data-route="locations"]').waitFor()
  const shortcuts=page.getByRole('group',{name:'Quick status filters, counts before other filters'})
  await shortcuts.getByRole('button',{name:/Inactive/}).click()
  await page.getByRole('button',{name:'Open record QA Store 29',exact:true}).waitFor()
  assert.equal(await page.getByRole('button',{name:'Open record QA Store 00',exact:true}).count(),0)
  await shortcuts.getByRole('button',{name:/^All/}).click()
  await page.getByRole('button',{name:'Open record QA Store 00',exact:true}).waitFor()
  // Register viewport is focusable, explicitly labelled, and holds the sticky header and identifier.
  const viewport=page.locator('.axis-register-viewport')
  assert.equal(await viewport.locator('.data-head').evaluate(el=>getComputedStyle(el).position),'sticky')
  assert.equal(await viewport.locator('.data-row [data-primary=true]').first().evaluate(el=>getComputedStyle(el).position),'sticky')
  await page.getByRole('button',{name:'Open record QA Store 00',exact:true}).click()
  const store=page.getByRole('dialog',{name:'Store details'})
  await store.getByRole('button',{name:'Edit record'}).waitFor()
  await page.screenshot({path:'visual-artifacts/record-detail-actions.png',animations:'disabled'})
  await store.getByRole('button',{name:'Close details'}).click()
  await page.getByRole('button',{name:'Open global search'}).click()
  await page.getByRole('textbox',{name:'Search system'}).fill('article master')
  await page.getByRole('dialog',{name:'Global search'}).getByRole('button').filter({hasText:'Article master'}).click()
  const catalogue=page.getByRole('region',{name:'Article catalogue',exact:true})
  await catalogue.getByRole('button',{name:'Inspect Article catalogue record qa-a0'}).click()
  const inspection=page.getByRole('dialog',{name:'Article catalogue details'})
  await inspection.getByText('Synthetic Rice',{exact:true}).waitFor()
  assert.equal(await inspection.getByRole('button',{name:'Edit record'}).count(),0)
  await inspection.getByRole('button',{name:'Close details'}).click()
  await catalogue.getByRole('button',{name:'Open Article catalogue record qa-a0'}).click()
  await page.getByText('Edit unit conversions',{exact:true}).waitFor()
  assert.equal(f.writes(),0)
 }finally{await f.context.close()}
 console.log('Record detail tests passed: desktop/mobile, search, relationships, recorded activity, unavailable audit, retry, status filters, pinned identifiers and permitted actions.')
}finally{await browser.close()}
