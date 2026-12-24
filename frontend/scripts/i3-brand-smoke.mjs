// One-time visual acceptance with synthetic identity; no client or transaction writes.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const base='http://127.0.0.1:3100',original='http://127.0.0.1:3000',out='visual-artifacts'
async function loginColors(page){return page.evaluate(()=>Object.fromEntries(['.hotel-auth-page','.hotel-auth-stage','.hotel-auth-card','.hotel-auth-submit'].map(selector=>{const style=getComputedStyle(document.querySelector(selector));return [selector,[style.color,style.backgroundColor,style.backgroundImage,style.borderColor]]})))}
async function workspaceColors(page){return page.evaluate(()=>{const root=getComputedStyle(document.querySelector('.application-root')),sidebar=getComputedStyle(document.querySelector('.neo-sidebar'));return [root.getPropertyValue('--hotel-nav').trim(),root.getPropertyValue('--hotel-gold').trim(),sidebar.backgroundColor,sidebar.color]})}
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true})
try {
 for(const viewport of [{width:1440,height:900,label:'desktop'},{width:390,height:844,label:'mobile'}]){
  const context=await browser.newContext({viewport,reducedMotion:'reduce'})
  try {
   const page=await context.newPage()
   await page.route('**/api/**',route=>route.fulfill({status:200,contentType:'application/json',body:'{"enabled":false}'}))
   await page.goto(original+'/login')
   await page.locator('.hotel-auth-page').waitFor()
   const originalLoginColors=await loginColors(page)
   await page.goto(base+'/login')
   await page.locator('.hotel-auth-brand').getByText('I3 SOLUTIONS',{exact:true}).waitFor()
   assert.equal(await page.title(),'I3 Solutions')
   assert.deepEqual(await loginColors(page),originalLoginColors,'I3 login inherits the existing system palette')
   assert.equal(await page.locator('html').getAttribute('data-product-brand'),'i3')
   assert.ok((await page.locator('.hotel-auth-brand').textContent()).includes('Business Management System'))
   assert.ok((await page.locator('.hotel-auth-credit').innerText()).includes('Powered by Tafiti Automate'))
   assert.ok(!(await page.locator('.hotel-auth-credit').innerText()).includes('Integrity • Insights • Impact'))
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Login fits the viewport')
   await page.screenshot({path:out+'/i3-login-'+viewport.label+'.png',fullPage:true,animations:'disabled'})
   await page.goto(base+'/retail-demo')
   await page.getByText('I3 SOLUTIONS',{exact:true}).waitFor()
   assert.ok((await page.title()).includes('I3 Solutions'))
   assert.ok((await page.locator('.adr-tag').innerText()).includes('TRAINING ONLY'))
  }finally{await context.close()}
 }
 const identity={id:'i3-qa',username:'i3-qa',name:'I3 QA',role:'Cashier',branch_id:'qa-property',branch_name:'QA Market',is_staff:true,is_superuser:false,deployment_profile:'retail_preview',industry_modules:['core','retail_catalogue','retail_checkout','retail_returns','retail_analytics','retail_devices'],permissions:['inventory.view_item','inventory.view_category']}
 const context=await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'})
 try {
  await context.addInitScript(identity=>{
   localStorage.setItem('hms_user',JSON.stringify(identity))
   localStorage.setItem('hms_token','q'.repeat(40))
   localStorage.setItem('hms_last_activity',String(Date.now()))
  },identity)
  const page=await context.newPage()
  await page.route('**/api/**',async route=>{
   const req=route.request(),path=new URL(req.url()).pathname.replace(/\/$/,'')
   let result=[]
   if(path.endsWith('/auth/me'))result=identity
   else if(path.endsWith('/api/session'))result={authenticated:true}
   else if(path.endsWith('/branches'))result=[{id:'qa-property',name:'QA Market'}]
   else if(path.endsWith('/retail-catalogue'))result={stores:[{id:'qa-outlet',name:'QA counter'}],results:[],count:0,manager:false}
   else if(path.endsWith('/retail-checkout/tills'))result={pilot_enabled:false,fictional_demo:false,tills:[]}
   assert.ok(!path.endsWith('/retail-checkout/cash'),'No cash transaction permitted in brand smoke')
   await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(result)})
  })
  await page.goto(base)
  await page.locator('.neo-sidebar .neo-brand-copy strong').waitFor()
  assert.equal(await page.locator('.neo-sidebar .neo-brand-copy strong').textContent(),'I3 SOLUTIONS')
  await page.locator('.neo-workspace[data-route="retail-checkout"]').waitFor()
  assert.equal(await page.locator('.neo-sidebar').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(54, 81, 75)','I3 supermarket inherits the same evergreen palette')
  assert.equal(await page.locator('.neo-nav-item[data-route="bar-pos"]').count(),0)
  assert.equal(await page.locator('.hotel-system-footer').innerText(),'Powered by Tafiti Automate')
  await page.screenshot({path:out+'/i3-retail-workspace.png',fullPage:true,animations:'disabled'})
 }finally{await context.close()}
 const hotelIdentity={...identity,id:'i3-hotel-qa',role:'Cost Controller',branch_name:'QA Hotel',deployment_profile:'hospitality',industry_modules:['core','hospitality'],permissions:['inventory.view_supplieritemprice','inventory.view_item','inventory.view_category']}
 const hotelContext=await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'})
 try{
  await hotelContext.addInitScript(identity=>{
   localStorage.setItem('hms_user',JSON.stringify(identity))
   localStorage.setItem('hms_token','q'.repeat(40))
   localStorage.setItem('hms_last_activity',String(Date.now()))
   localStorage.setItem('hms_appearance',JSON.stringify({mode:'light',accentName:'Emerald',density:'Airy'}))
  },hotelIdentity)
  const page=await hotelContext.newPage()
  await page.route('**/api/**',async route=>{
   const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
   const result=path.endsWith('/auth/me')?hotelIdentity:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'QA Hotel'}]:[]
   await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(result)})
  })
  await page.goto(original)
  await page.locator('.neo-app-shell[data-ui-design="hospitality-evergreen"]').waitFor()
  const originalColors=await workspaceColors(page)
  await page.goto(base)
  await page.locator('.neo-app-shell[data-ui-design="hospitality-evergreen"]').waitFor()
  assert.equal(await page.locator('.neo-sidebar .neo-brand-copy strong').textContent(),'I3 SOLUTIONS')
  assert.equal(await page.locator('.application-root.axis-retail-shell').count(),0,'I3 must not force the retail theme onto a hotel')
  assert.deepEqual(await workspaceColors(page),originalColors,'I3 hotel inherits the existing system palette')
  assert.equal(await page.locator('.hotel-system-footer').innerText(),'Powered by Tafiti Automate')
  await page.screenshot({path:out+'/i3-hotel-workspace.png',fullPage:true,animations:'disabled'})
 }finally{await hotelContext.close()}
 console.log('I3 brand desktop/mobile login and original hospitality/retail palettes verified.')
}finally{await browser.close()}
