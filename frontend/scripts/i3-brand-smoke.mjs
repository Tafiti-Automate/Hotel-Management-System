// One-time visual acceptance with synthetic identity; no client or transaction writes.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const base='http://127.0.0.1:3100',out='visual-artifacts'
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true})
try {
 for(const viewport of [{width:1440,height:900,label:'desktop'},{width:390,height:844,label:'mobile'}]){
  const context=await browser.newContext({viewport,reducedMotion:'reduce'})
  try {
   const page=await context.newPage()
   await page.route('**/api/**',route=>route.fulfill({status:200,contentType:'application/json',body:'{"enabled":false}'}))
   await page.goto(base+'/login')
   await page.locator('.hotel-auth-brand').getByText('I3 SOLUTIONS',{exact:true}).waitFor()
   assert.equal(await page.title(),'I3 Solutions')
   assert.equal(await page.locator('html').getAttribute('data-product-brand'),'i3')
   assert.ok((await page.locator('.hotel-auth-brand').textContent()).includes('Business Management System'))
   assert.ok((await page.locator('.hotel-auth-credit').innerText()).includes('Integrity • Insights • Impact'))
   assert.equal(await page.getByText('Powered by Tafiti Automate',{exact:true}).count(),0)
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
  assert.equal(await page.locator('.neo-sidebar').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(20, 40, 63)')
  assert.equal(await page.locator('.neo-nav-item[data-route="bar-pos"]').count(),0)
  assert.equal(await page.getByText('Powered by Tafiti Automate',{exact:true}).count(),0)
  await page.screenshot({path:out+'/i3-retail-workspace.png',fullPage:true,animations:'disabled'})
 }finally{await context.close()}
 console.log('I3 brand desktop/mobile login, training and authenticated workspace verified.')
}finally{await browser.close()}
