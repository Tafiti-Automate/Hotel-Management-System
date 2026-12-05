// Isolated browser smoke tests. No production login, mutations or remote hotel data.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
const base='http://127.0.0.1:3000'
const out='visual-artifacts'
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true})
const widths=[{width:1440,height:900,label:'desktop'},{width:820,height:1180,label:'tablet'},{width:390,height:844,label:'mobile'}]
const user={id:'qa-user',name:'Visual QA',username:'visual-qa',role:'Cost Controller',branch_id:'qa-property',branch_name:'Test Property',is_staff:true,is_superuser:false,permissions:['inventory.view_supplieritemprice','inventory.view_item','inventory.view_category']}
const rgb=hex=>'rgb('+hex.match(/../g).map(x=>parseInt(x,16)).join(', ')+')'
async function color(page,selector,property,expected){
  const actual=await page.locator(selector).first().evaluate((el,p)=>getComputedStyle(el).getPropertyValue(p).trim(),property)
  assert.equal(actual,expected,selector+' '+property)
}
async function screen(page,name){await page.screenshot({path:out+'/'+name+'.png',fullPage:true,animations:'disabled'})}
try {
 for(const viewport of widths){
  const context=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
  const page=await context.newPage()
  try{
   await page.goto(base)
   await page.locator('.hotel-auth-page').waitFor()
   await color(page,'.hotel-auth-submit','background-color',rgb('D4A62A'))
   const loginFits=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2)
   assert.ok(loginFits,'Login should fit '+viewport.label)
   await screen(page,'login-'+viewport.label)
  }finally{await context.close()}
  for(const mode of ['light','dark']){
   const ctx=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
   try{
    await ctx.addInitScript(({user,mode})=>{
      localStorage.setItem('hms_user',JSON.stringify(user))
      localStorage.setItem('hms_token','q'.repeat(40))
      localStorage.setItem('hms_last_activity',String(Date.now()))
      localStorage.setItem('hms_appearance',JSON.stringify({mode,accentName:'Emerald',density:'Airy'}))
    },{user,mode})
    const page=await ctx.newPage()
    await page.route('**/api/**',async route=>{
      const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
      const payload=path.endsWith('/auth/me')?user:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'Test Property'}]:[]
      await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
    })
    await page.goto(base)
    await page.locator('.neo-workspace').waitFor()
    await color(page,'.application-root','--bg',mode==='dark'?'#172626':'#EAF1F1').catch(async()=>{
      const value=await page.locator('.application-root').evaluate(el=>getComputedStyle(el).getPropertyValue('--bg').trim().toUpperCase())
      assert.equal(value,mode==='dark'?'#172626':'#EAF1F1')
    })
    await color(page,'.neo-workspace','background-color',rgb(mode==='dark'?'172626':'EAF1F1'))
    await screen(page,'dashboard-'+mode+'-'+viewport.label)
    if(viewport.label==='desktop'){
      const supplier=page.locator('.neo-nav-item').filter({hasText:'Supplier prices'}).first()
      if(await supplier.isVisible()){
        await supplier.click()
        await page.locator('.quote-v2').waitFor()
        await screen(page,'supplier-quotations-'+mode)
      }
    }
   }finally{await ctx.close()}
  }
 }
}finally{await browser.close()}
