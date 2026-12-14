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
    if(viewport.label==='desktop') {
      await color(page,'.neo-nav-item','border-top-left-radius','6px')
      assert.equal(await page.locator('.neo-nav-item .neo-nav-icon svg[data-axis-icon]').count(),await page.locator('.neo-nav-item').count(),'Every navigation item uses an SVG')
      assert.equal(await page.locator('.neo-sidebar [data-icon-unmapped]').count(),0,'Sidebar must not use unmapped icons')
      const collapsed=page.getByRole('button',{name:'Collapse navigation'})
      if(await collapsed.isVisible()){await collapsed.click();assert.ok(await page.locator('.neo-nav-item[aria-label]').count()>0);await page.getByRole('button',{name:'Expand navigation'}).click()}
      const duration=await page.locator('.application-root').evaluate(el=>getComputedStyle(el).getPropertyValue('--axis-motion-drawer').trim())
      const durationMs=duration.endsWith('ms')?parseFloat(duration):duration.endsWith('s')?parseFloat(duration)*1000:NaN
      assert.ok(Math.abs(durationMs-180)<0.01,'Drawer motion duration must equal 180ms, got '+duration)
      const timings=await page.evaluate(()=>{const navigation=performance.getEntriesByType('navigation')[0];return {domContentLoaded:navigation?.domContentLoadedEventEnd,load:navigation?.loadEventEnd}})
      console.log('Synthetic navigation timing',mode,JSON.stringify(timings))
    }
    await screen(page,'dashboard-'+mode+'-'+viewport.label)
    if(viewport.label==='mobile'&&mode==='light'){
      await ctx.setOffline(true)
      await page.locator('.axis-connection-notice[data-state=offline]').waitFor()
      assert.ok(await page.locator('.axis-connection-notice').getByText('Connection lost',{exact:true}).isVisible())
      await screen(page,'mobile-offline-notice')
      await ctx.setOffline(false)
      await page.locator('.axis-connection-notice[data-state=recovered],.axis-connection-notice[data-state=server]').waitFor()
      await page.getByRole('button',{name:'Refresh confirmed data'}).click()
      await page.locator('.axis-connection-notice').waitFor({state:'hidden'})
    }
    assert.equal(await page.locator('.neo-nav-item').filter({hasText:'Security Centre'}).count(),0,'Cost Controller must not see Security Centre')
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
 // Security Centre: separate browser contexts and synthetic responses only.
 const administrator={...user,id:'qa-admin',name:'Security QA',role:'System Administrator',is_superuser:true,permissions:[]}
 const fixture={
  as_of:'2026-12-05T12:00:00Z',scope:'Installation-wide',sessions:12,
  session_distribution:[{label:'employee',count:9},{label:'system',count:3}],
  failed_logins:24,failed_login_trend:[3,1,4,0,5,2,9].map((count,i)=>({date:'2026-11-'+String(24+i),count})),
  suspicious_count:1,suspicious:[{source:'192.0.*.*',count:9,last_seen:'2026-12-05T11:00:00Z',severity:'medium'}],
  restricted_count:1,restricted:[{user:'QA restricted account',reason:'Account disabled',status:'Restricted'}],
  audit_count:24,audit:[{id:'qa-audit',time:'2026-12-05T11:00:00Z',action:'login_failed',actor:'Unauthenticated / system'}],
  backup:{status:'Unverified',last_backup:null,restore_test:null,retention:null,storage_health:null}
 }
 for(const viewport of widths){
  for(const mode of ['light','dark']){
   const ctx=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
   try{
    await ctx.addInitScript(({administrator,mode})=>{
     localStorage.setItem('hms_user',JSON.stringify(administrator))
     localStorage.setItem('hms_token','q'.repeat(40))
     localStorage.setItem('hms_last_activity',String(Date.now()))
     localStorage.setItem('hms_appearance',JSON.stringify({mode,accentName:'Emerald',density:'Airy'}))
    },{administrator,mode})
    const page=await ctx.newPage()
    let failOverview=false
    await page.route('**/api/**',async route=>{
     const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
     if(path.endsWith('/security-centre')){
      await route.fulfill({status:failOverview?503:200,contentType:'application/json',body:JSON.stringify(failOverview?{detail:'QA unavailable'}:fixture)})
      return
     }
     const payload=path.endsWith('/auth/me')?administrator:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'Test Property'}]:[]
     await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
    })
    await page.goto(base)
    const launchpad=page.locator('.neo-module-card').filter({hasText:'Business Operations'})
    await launchpad.waitFor()
    await launchpad.click()
    await page.locator('.neo-workspace').waitFor()
    const nav=page.locator('.neo-nav-item').filter({hasText:'Security Centre'})
    if(viewport.width<=900){
     const mobile=page.locator('.neo-mobile-menu')
     if(await mobile.isVisible())await mobile.click()
     else await page.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')))
    }
    await nav.click()
    await page.locator('.security-centre').waitFor()
    await page.locator('.security-card').filter({hasText:'Active sessions'}).locator('strong').filter({hasText:'12'}).waitFor()
    assert.equal(await page.locator('.security-card').count(),6)
    assert.equal(await page.locator('.security-backup-row strong').filter({hasText:'Unverified'}).count(),4)
    assert.equal(await page.locator('.security-panel').filter({hasText:'Recent suspicious activities'}).getByText('192.0.*.*',{exact:true}).count(),1)
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Security Centre should fit '+viewport.label)
    await screen(page,'security-centre-'+mode+'-'+viewport.label)
    if(viewport.label==='desktop'&&mode==='light'){
     failOverview=true
     await page.getByRole('button',{name:'Refresh',exact:true}).click()
     await page.locator('.security-error').waitFor()
     assert.equal(await page.locator('.security-card').filter({hasText:'Active sessions'}).locator('strong').textContent(),'—')
    }
   }finally{await ctx.close()}
  }
 }
}finally{await browser.close()}
