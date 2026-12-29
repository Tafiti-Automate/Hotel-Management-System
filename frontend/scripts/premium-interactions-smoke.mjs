// Mocked authenticated journeys with local fictional records only.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const base='http://127.0.0.1:3000'
await mkdir('visual-artifacts',{recursive:true})
const browser=await chromium.launch({headless:true,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}:{})})
const body=payload=>({status:200,contentType:'application/json',body:JSON.stringify(payload)})
async function fixture(role,width,isAdmin=false){
 const ctx=await browser.newContext({viewport:{width,height:900},reducedMotion:width<500?'reduce':'no-preference'})
 const identity={id:'qa-premium-'+role,name:'Synthetic '+role,username:'qa-premium',role,employee_id:'qa-employee',branch_id:'qa-property',branch_name:'Test Property',is_staff:true,is_superuser:isAdmin,permissions:isAdmin?[]:['hospitality.view_room','hospitality.view_reservation','hospitality.view_roomtype','hospitality.view_guestfolio']}
 await ctx.addInitScript(identity=>{localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))},identity)
 const page=await ctx.newPage()
 await page.route('**/api/**',route=>{
  const url=new URL(route.request().url()),path=url.pathname.replace(/\/$/,'')
  if(path.endsWith('/global-command-search')&&url.searchParams.get('q')==='qa-outage')return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Synthetic search outage'})})
  const items=Array.from({length:28},(_,i)=>({id:'qa-a'+i,name:'Synthetic Article '+i,sku:'QA-A'+i,base_unit_name:'Each',category_name:'Food',expiry_tracking:true,batch_tracking:true,is_active:true}))
  const data=path.endsWith('/auth/me')?identity:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'Test Property'}]:path.endsWith('/items')?items:path.endsWith('/hospitality-accommodation-billing')?{room_types:[],plans:[],reservations:[],folios:[],departures:[]}:path.endsWith('/hospitality-guests')?[]:[]
  return route.fulfill(body(data))
 })
 return {ctx,page}
}
try{
 for(const width of [1440,390]){
  const {ctx,page}=await fixture('Front Office Manager',width)
  try{
   await page.goto(base+'/front-desk/reservations')
   await page.locator('.neo-workspace').waitFor()
   // Account switch operates with keyboard; no business state mutation.
   await page.getByRole('button',{name:'Open account menu'}).click()
   const dark=page.getByRole('switch',{name:'Dark appearance',exact:true})
   await dark.focus()
   assert.equal(await dark.locator('.axis-switch-thumb').evaluate(el=>getComputedStyle(el).transitionDuration),width<500?'0s':'0.18s')
   await page.keyboard.press('Space')
   await page.locator('.application-root.mode-dark').waitFor()
   assert.equal(await dark.getAttribute('aria-checked'),'true')
   await dark.click();await page.locator('.application-root.mode-light').waitFor()
   const density=page.getByRole('switch',{name:'Compact workspace',exact:true})
   await density.click()
   assert.equal(await page.locator('.application-root').getAttribute('data-density'),'compact')
   await density.click()
   await page.getByRole('button',{name:'Close profile menu'}).click()
   // Command palette follows the role's actual sidebar, including hotel billing.
   const search=page.getByRole('button',{name:'Open global search'})
   if(await search.isVisible())await search.click()
   else await page.keyboard.press('Control+k')
   const palette=page.getByRole('dialog',{name:'Global search'})
   await palette.waitFor()
   const input=palette.getByRole('textbox',{name:'Search system'})
   await input.fill('security centre')
   await palette.getByText('No results found',{exact:true}).waitFor()
   assert.equal(await palette.getByRole('button').filter({hasText:'Security Centre'}).count(),0)
   if(width===1440){await input.fill('qa-outage');await palette.getByText(/Live document search is unavailable/).waitFor();assert.equal(await palette.getByText('No results found',{exact:true}).count(),0)}
   await input.fill('accommodation billing')
   await palette.getByRole('button').filter({hasText:'Accommodation Billing'}).waitFor()
   await page.screenshot({path:'visual-artifacts/premium-command-'+width+'.png'})
   await input.press('Enter')
   await page.locator('.neo-workspace[data-route="accommodation-billing"]').waitFor()
   await page.getByRole('heading',{name:'Accommodation Billing',exact:true,level:1}).waitFor()
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2))
  }finally{await ctx.close()}
 }
 const {ctx,page}=await fixture('System Administrator',1440,true)
 try{
  await page.goto(base)
  const launcher=page.locator('.neo-module-card').filter({hasText:'Business Operations'})
  await launcher.waitFor();await launcher.click()
  await page.locator('.neo-workspace').waitFor()
  await page.getByRole('button',{name:'Open global search'}).click()
  await page.getByRole('textbox',{name:'Search system'}).fill('article master')
  await page.getByRole('dialog',{name:'Global search'}).getByRole('button').filter({hasText:'Article master'}).click()
  const catalogue=page.getByRole('region',{name:'Article catalogue',exact:true})
  await catalogue.waitFor()
  await catalogue.getByRole('button',{name:'View',exact:true}).click()
  const settings=catalogue.locator('.axis-table-view')
  await settings.getByRole('switch',{name:'Compact rows'}).click()
  const pinned=settings.getByRole('switch',{name:'Pin first column'})
  assert.equal(await pinned.getAttribute('aria-checked'),'true','Reference column pinned by default')
  await pinned.click()
  assert.equal(await catalogue.getAttribute('data-view-pinned'),'false')
  await pinned.click()
  await settings.getByRole('checkbox',{name:'Expiry tracking'}).uncheck()
  assert.equal(await catalogue.getByRole('columnheader',{name:'Expiry tracking'}).count(),0)
  assert.equal(await catalogue.getAttribute('data-view-compact'),'true')
  assert.equal(await catalogue.getAttribute('data-view-pinned'),'true')
  assert.equal(await catalogue.getByRole('columnheader',{name:'Article code'}).count(),1)
  await catalogue.getByRole('button',{name:'Open Article catalogue record qa-a0'}).click()
  await page.getByText('Expiry tracking',{exact:true}).last().waitFor()
  await page.screenshot({path:'visual-artifacts/premium-table-settings.png'})
  // Persistence is presentation-only; the record never disappears from the register.
  await page.reload()
  await Promise.race([launcher.waitFor(),catalogue.waitFor()])
  if(await launcher.isVisible()){
   await launcher.click()
   await page.locator('.neo-workspace').waitFor()
  }
  if(!(await catalogue.isVisible())){
   await page.getByRole('button',{name:'Open global search'}).click()
   await page.getByRole('textbox',{name:'Search system'}).fill('article master')
   await page.getByRole('dialog',{name:'Global search'}).getByRole('button').filter({hasText:'Article master'}).click()
  }
  await catalogue.waitFor()
  await page.waitForFunction(()=>document.querySelector('.axis-table-ux[aria-label="Article catalogue"]')?.getAttribute('data-view-compact')==='true')
  assert.equal(await catalogue.getAttribute('data-view-compact'),'true')
  assert.equal(await catalogue.getByRole('columnheader',{name:'Expiry tracking'}).count(),0)
  await catalogue.getByRole('button',{name:/^View/}).click()
  await catalogue.getByRole('button',{name:'Reset view',exact:true}).click()
  assert.equal(await catalogue.getByRole('columnheader',{name:'Expiry tracking'}).count(),1)
  assert.ok(await catalogue.evaluate(el=>el.getBoundingClientRect().right<=innerWidth+2))
 }finally{await ctx.close()}
 console.log('Premium interaction tests passed: role-aware command search, keyboard switches, scoped persisted views, column recovery and desktop/mobile layout.')
}finally{await browser.close()}
