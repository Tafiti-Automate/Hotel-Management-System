// Isolated browser smoke tests. No production login, mutations or remote hotel data.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir,writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { installObservers, collectEvidence, summarizeEvidence } from './ux-evidence.mjs'
const require=createRequire(import.meta.url)
const axePath=require.resolve('axe-core/axe.min.js')
const evidence=[]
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
async function screen(page,name){
 await page.screenshot({path:out+'/'+name+'.png',fullPage:true,animations:'disabled'})
 if(name==='mobile-offline-notice')return
 const row=await collectEvidence(page,axePath)
 evidence.push({name,...row})
 console.log('UX evidence',name,JSON.stringify(row.metrics),'accessibility findings',row.accessibility.length)
}
try {
 for(const viewport of widths){
  const context=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
  await context.addInitScript(installObservers)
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
    await ctx.addInitScript(installObservers)
    const page=await ctx.newPage()
    let ledgerReads=0, itemReads=0, unnecessaryReads=0
    await page.route('**/api/**',async route=>{
      const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
      if(['/employees','/inventory-balances','/purchase-orders','/purchase-order-items'].some(suffix=>path.endsWith(suffix))&&new URL(route.request().url()).searchParams.get('page_size')==='100')unnecessaryReads++
      if(path.endsWith('/items')&&viewport.label==='desktop'&&mode==='light'){
       const url=new URL(route.request().url());itemReads++
       assert.equal(url.searchParams.get('page_size'),'100','Startup must explicitly request bounded larger pages')
       const p=Number(url.searchParams.get('page')||1),start=(p-1)*100
       const results=Array.from({length:Math.max(0,Math.min(100,525-start))},(_,i)=>({id:'qa-item-'+(start+i),name:'QA Article '+(start+i),sku:'QA-'+(start+i),is_active:true}))
       const next=new URL(url);next.searchParams.set('page',String(p+1))
       await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({count:525,results,next:p<6?next.toString():null,previous:null})});return
      }
      if(path.endsWith('/stock-ledger')){ledgerReads++;await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({count:525,results:[],next:route.request().url()+'?page=2',previous:null})});return}
      if(['/inventory-batches','/reorder-rules','/stock-issues','/stock-issue-items','/store-returns','/requisitions','/requisition-items','/approvals'].some(suffix=>path.endsWith(suffix))){await route.fulfill({status:403,contentType:'application/json',body:JSON.stringify({detail:'Synthetic role restriction'})});return}
      const payload=path.endsWith('/auth/me')?user:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'Test Property'}]:[]
      await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
    })
    await page.goto(base)
    await page.locator('.neo-workspace').waitFor()
    await page.locator('.neo-sync-state.is-live').waitFor({state:'attached'})
    assert.equal(ledgerReads,0,'Startup must not enumerate stock movement history')
    assert.equal(unnecessaryReads,0,'Limited Cost Controller fixture must not request known-ungranted model lists')
    if(viewport.label==='desktop'&&mode==='light')assert.equal(itemReads,6,'All 525 synthetic article records must be retrieved in six pages')
    assert.equal(await page.locator('.axis-connection-notice[data-state=server]').count(),0,'Expected role denials do not make the backend unavailable')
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
      if(await collapsed.isVisible()){await collapsed.click();assert.ok(await page.locator('.neo-nav-item[aria-label]').count()>0);await page.waitForFunction(()=>{const s=document.querySelector('.neo-sidebar').getBoundingClientRect(),m=document.querySelector('.neo-app-main').getBoundingClientRect();return s.width<90&&Math.abs(s.right-m.left)<=2});await page.getByRole('button',{name:'Expand navigation'}).click()}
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
    await ctx.addInitScript(installObservers)
    const page=await ctx.newPage()
    let failOverview=false,failHealth=false
    const failShared=viewport.label==='desktop'&&mode==='light'
    await page.route('**/api/**',async route=>{
     const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
     if(failShared&&path.endsWith('/items')){await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Synthetic catalogue outage'})});return}
     if(path.endsWith('/system-health')){
      const healthFixture={as_of:fixture.as_of,scope:'Installation-wide',application:{status:'responding'},database:{status:'available',latency_ms:4.2},payment_attention:{unknown:1,mismatch:2,pending_over_15m:3,evidence_pending:4},external_monitoring:{uptime:'Unverified',api_history:'Unverified',database_resources:'Unverified',scheduled_jobs:'Unverified',deployment:'Unverified',backup_restore:'Unverified'}}
      await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(failHealth?[]:healthFixture)})
      return
     }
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
    if(failShared){await page.getByRole('heading',{name:'Workspace data unavailable'}).waitFor();assert.equal(await page.locator('.neo-workspace').getAttribute('data-snapshot-mode'),'core')}
    const nav=page.locator('.neo-nav-item').filter({hasText:'Security Centre'})
    if(viewport.width<=900){
     const mobile=page.locator('.neo-mobile-menu')
     if(await mobile.isVisible())await mobile.click()
     else await page.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')))
    }
    await nav.click()
    await page.locator('.security-centre').waitFor()
    if(failShared){assert.equal(await page.locator('.neo-workspace').getAttribute('data-snapshot-mode'),'core');assert.equal(await page.locator('.axis-connection-notice[data-state=server]').count(),0)}
    await page.locator('.security-card').filter({hasText:'Active sessions'}).locator('strong').filter({hasText:'12'}).waitFor()
    assert.equal(await page.locator('.security-kpis').first().locator('.security-card').count(),6)
    const healthPanel=page.getByRole('region',{name:'System health and reliability'})
    await healthPanel.getByText('4.2 ms',{exact:true}).waitFor()
    assert.equal(await healthPanel.locator('.security-card').count(),6)
    assert.equal(await page.locator('.security-bottom > .security-panel').filter({hasText:'Backup health'}).locator('.security-backup-row strong').filter({hasText:'Unverified'}).count(),4)
    assert.equal(await page.locator('.security-panel').filter({hasText:'Recent suspicious activities'}).getByText('192.0.*.*',{exact:true}).count(),1)
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Security Centre should fit '+viewport.label)
    await screen(page,'security-centre-'+mode+'-'+viewport.label)
    if(viewport.label==='desktop'&&mode==='light'){
     failOverview=true;failHealth=true
     await page.getByRole('button',{name:'Refresh',exact:true}).click()
     await page.getByRole('alert').filter({hasText:'Reliability snapshot unavailable'}).waitFor()
     await page.locator('.security-card').filter({hasText:'Active sessions'}).locator('strong').filter({hasText:'—'}).waitFor()
     assert.equal(await page.locator('.security-card').filter({hasText:'Active sessions'}).locator('strong').textContent(),'—')
    }
   }finally{await ctx.close()}
  }
 }
 // Role workspace entry checks use synthetic identities and mock responses.
 const posView=['hospitality.view_poscheck']
 const kitchen=['hospitality.view_kitchenorderticket','hospitality.change_kitchenorderticket']
 const fb=['hospitality.view_postable','hospitality.view_posmembership','hospitality.view_posreservation','hospitality.view_poscheck']
 const hr=['employees.view_employee','departments.view_department']
 const purchasing=['procurement.view_purchaserequisition','procurement.view_purchaseorder']
 const finance=['finance.view_supplierinvoice','finance.view_supplierpayment','procurement.view_purchaseorder']
 const stock=['inventory.view_storerequisition','inventory.view_inventorybalance','inventory.view_storelocation']
 const roles=[
  ['System Administrator','dashboard',[]],
  ['HR Manager','hr-dashboard',hr],
  ['Payroll Officer','hr-dashboard',hr],
  ['Department Supervisor','dashboard',[...stock,'inventory.add_storerequisition','materials_control.view_wasterecord']],
  ['Department Head','dashboard',[...stock,'materials_control.view_wasterecord']],
  ['Cost Controller','dashboard',[...stock,'inventory.view_item','inventory.view_inventorybatch','vendors.view_supplier']],
  ['Store Keeper','dashboard',stock],
  ['Procurement Manager','dashboard',purchasing],
  ['Financial Manager','dashboard',finance],
  ['Accounts Payable Clerk','workflow-pay',finance],
  ['General Manager','dashboard',finance],
  ['Receiving Clerk','dashboard',[...purchasing,'procurement.view_goodsreceiptnote']],
  ['Receptionist','front-desk-reservations',['hospitality.view_reservation','hospitality.view_room','hospitality.view_customer','hospitality.view_guestfolio']],
  ['Reservations Agent','front-desk-reservations',['hospitality.view_reservation']],
  ['Front Office Manager','front-office-dashboard',['hospitality.view_reservation','hospitality.view_room','hospitality.view_roomtype','hospitality.view_customer','hospitality.view_guestfolio']],
  ['Bartender','bar-pos',posView],
  ['Waiter','bar-pos',posView],
  ['Cashier','bar-pos',posView],
  ['Bar Supervisor','bar-pos',fb],
  ['F&B Manager','pos-operations-management',fb],
  ['Chef','kitchen-display',kitchen],
  ['Housekeeper','housekeeping-centre',['hospitality.view_room']],
  ['Housekeeping Supervisor','housekeeping-centre',['hospitality.view_room']],
  ['Engineering Supervisor','maintenance-centre',['hospitality.view_room']],
  ['Laundry Supervisor','laundry-centre',['hospitality.view_room']],
  ['Minibar Supervisor','minibar-centre',['hospitality.view_room']],
  ['Banquet & Events Supervisor','events-centre',['hospitality.view_room']],
  ['Recreation Supervisor','recreation-centre',['hospitality.view_room']]
 ]
 for(const [role,expected,permissions] of roles){
  const identity={...user,id:'qa-'+role.toLowerCase().replace(/[^a-z]+/g,'-'),name:'Synthetic '+role,employee_id:'qa-assigned-employee',role,permissions}
  for(const viewport of [widths[0],widths[2]]){
   const ctx=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
   try{
    await ctx.addInitScript(installObservers)
    await ctx.addInitScript(({identity})=>{
     localStorage.setItem('hms_user',JSON.stringify(identity))
     localStorage.setItem('hms_token','q'.repeat(40))
     localStorage.setItem('hms_last_activity',String(Date.now()))
    },{identity})
    const page=await ctx.newPage()
    let catalogueReads=0
    await page.route('**/api/**',async route=>{
     const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
     if(path.endsWith('/items'))catalogueReads++
     const payload=path.endsWith('/auth/me')?identity:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'Test Property'}]:path.endsWith('/housekeeping-centre')?{rooms:[],tasks:[]}:path.endsWith('/maintenance-centre')?{records:[],rooms:[]}: []
     await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
    })
    await page.goto(base)
    if(role==='System Administrator')await page.getByRole('button',{name:/Business Operations/}).click()
    try{await page.locator('.neo-workspace[data-route="'+expected+'"]').waitFor()}catch(error){console.error('Role landing failed',role,'expected',expected,'path',new URL(page.url()).pathname);await page.screenshot({path:out+'/role-landing-error-'+identity.id+'-'+viewport.label+'.png',fullPage:true});throw error}
    const independentlyLoaded=['front-desk-reservations','front-office-dashboard','bar-pos','housekeeping-centre','maintenance-centre','laundry-centre','minibar-centre','events-centre','recreation-centre','kitchen-display','pos-operations-management'].includes(expected)
    await page.locator('.neo-workspace[data-snapshot-mode="'+(independentlyLoaded?'core':'full')+'"]').waitFor({state:'attached'})
    await page.locator('.neo-route-skeleton').waitFor({state:'hidden'})
    if(independentlyLoaded)assert.equal(catalogueReads,0,role+' must not load the unrelated catalogue at startup')
    const label='role-'+identity.id+'-'+viewport.label
    await screen(page,label)
    assert.equal(await page.locator('.neo-sidebar [data-icon-unmapped]').count(),0,label+' has unmapped navigation icons')
    const navItems=page.locator('.neo-nav-item')
    assert.equal(await navItems.first().getAttribute('data-route'),expected,label+' primary menu must open first')
    const routes=await navItems.evaluateAll(items=>items.map(item=>item.getAttribute('data-route')))
    assert.equal(routes.length,new Set(routes).size,label+' duplicate navigation routes')
    if(role!=='System Administrator')assert.equal(await navItems.filter({hasText:'Security Centre'}).count(),0,label+' must not display security centre')
    if(role!=='Chef')assert.equal(routes.includes('kitchen-display'),false,label+' must not expose kitchen actions')
    if(!['F&B Manager','Bar Supervisor'].includes(role))assert.equal(routes.includes('pos-operations-management'),false,label+' must not expose POS administration')
    if(['Chef','F&B Manager','Cost Controller'].includes(role))assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),label+' must fit viewport')
   }finally{await ctx.close()}
  }
 }

 // Lost opening response for a walk-in check must not create a second check
 // when the bartender double-clicks or recovers the original reference.
 {
  const identity={...user,id:'qa-bartender-recovery',employee_id:'employee-qa',name:'Synthetic bartender',role:'Bartender',permissions:['hospitality.view_poscheck','hospitality.add_poscheck']}
  const ctx=await browser.newContext({viewport:{width:390,height:844},reducedMotion:'reduce'})
  try{
   await ctx.addInitScript(({identity})=>{
    localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))
   },{identity})
   const page=await ctx.newPage()
   const outlet={id:'qa-outlet',name:'Recovery bar'}
   let writes=0,original=null
   await page.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname.replace(/\/$/,'')
    let payload=[]
    if(path.endsWith('/auth/me'))payload=identity
    else if(path.endsWith('/api/session'))payload={authenticated:true}
    else if(path.endsWith('/branches'))payload=[{id:'qa-property',name:'Test Property'}]
    else if(path.endsWith('/hospitality-pos-checks/outlets'))payload=[outlet]
    else if(path.endsWith('/hospitality-pos-checks')){
     if(req.method()==='POST'){
      writes++
      original={...req.postDataJSON(),id:'qa-check',status:'open',opened_by:'employee-qa'}
      await route.abort('internetdisconnected');return
     }
     payload=original?[original]:[]
    }else if(path.endsWith('/hospitality-pos-checks/document-options'))payload={footer_note:'',kot_notes:[]}
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
   })
   await page.goto(base)
   await page.locator('.neo-workspace[data-route="bar-pos"]').waitFor()
   await page.getByRole('button',{name:'Walk-in',exact:true}).click()
   const check=page.getByRole('dialog',{name:'Open walk-in check'})
   await check.getByLabel('Table / walk-in reference').fill('Walk-in')
   const open=check.getByRole('button',{name:'Open POS check',exact:true})
   await open.waitFor();await page.waitForFunction(()=>Array.from(document.querySelectorAll('button')).some(b=>b.textContent.includes('Open POS check')&&!b.disabled))
   await open.evaluate(button=>{button.click();button.click()})
   await check.getByRole('alert').filter({hasText:'POS check opening not confirmed'}).waitFor()
   assert.equal(writes,1)
   assert.ok(original.reference.startsWith('POS-'))
   assert.equal(await page.getByLabel('Check reference (optional)').inputValue(),original.reference)
   assert.ok(await page.getByLabel('Check reference (optional)').isDisabled())
   await check.getByRole('button',{name:'Recover original check',exact:true}).click()
   await page.getByRole('status').filter({hasText:'Original check '+original.reference+' recovered'}).waitFor()
   assert.equal(writes,1,'Known original check is recovered without another write.')
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Recovered hotel POS should fit mobile')
  }finally{await ctx.close()}
 }
}finally{
 await writeFile(out+'/ux-evidence.json',JSON.stringify({environment:'Synthetic mocked API; headless Chromium; reduced motion; CI hardware',collectedAt:new Date().toISOString(),scenarios:evidence,summary:summarizeEvidence(evidence)},null,2))
 await browser.close()
}
