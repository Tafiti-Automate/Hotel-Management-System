// Read-only visual audit against the actual isolated Django role accounts.
// Never execute against Northflank or an operational database.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
if (process.env.AXIS_DISPOSABLE_BROWSER_CI !== '1' || !process.env.AXIS_BROWSER_CI_PASSWORD) throw Error('Disposable local browser CI only')
const origin='http://localhost:3000'
const out='visual-artifacts'
await mkdir(out,{recursive:true})
const keys=['manager','procurement','costcontroller','finance','payables','storekeeper','receiving','hod','supervisor','hr','payroll','frontoffice','receptionist','reservations','housekeeping','housekeeper','fbmanager','barsupervisor','bartender','waiter','chef','cashier','engineering','laundry','minibar','events','recreation','admin','retailcashier','retailmanager','retailcost','retailstores','retailfinance','retailreceiving','retailprocurement']
const selected=process.env.AXIS_LAYOUT_ROLES?.split(',').filter(Boolean)||keys
const viewports=[{width:1440,height:900,label:'desktop'},{width:820,height:1000,label:'tablet'},{width:390,height:844,label:'mobile'}]
const evidence=[],failures=[]
const covered=new Set()
const localBrowser=process.env.AXIS_LAYOUT_BROWSER_EXECUTABLE
const launch=()=>chromium.launch({headless:true,...(localBrowser?{executablePath:localBrowser,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']}:{})})
let browser=await launch()

async function settle(page,route){
 const workspace=page.locator('.neo-workspace[data-route="'+route+'"]')
 await workspace.waitFor()
 await page.locator('.neo-route-skeleton').waitFor({state:'hidden'})
 await page.locator('.neo-data-state').waitFor({state:'hidden',timeout:10000}).catch(()=>{})
 await page.waitForLoadState('networkidle',{timeout:1800}).catch(()=>{})
 assert.equal(await workspace.locator('.neo-screen-failure,.mc-access-denied').count(),0,route+' displays its authorized workspace')
 const text=(await workspace.innerText()).trim()
 assert.ok(text.length>0,route+' renders nonempty content')
 return workspace
}
async function nav(page,route){
 await page.setViewportSize({width:1440,height:900})
 const button=page.locator('.neo-nav-item[data-route="'+route+'"]')
 await button.waitFor({state:'attached'})
 const parent=button.locator('xpath=ancestor::section[contains(@class,"neo-nav-group")]').first()
 const collapsed=parent.locator('.neo-nav-heading[aria-expanded="false"]')
 if(await collapsed.count())await collapsed.click()
 await button.click()
 return settle(page,route)
}
async function verify(page,route,key,workspace,capture){
 for(const v of viewports){
  await page.setViewportSize({width:v.width,height:v.height})
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
  const metrics=await workspace.evaluate(el=>{
   const rect=el.getBoundingClientRect()
   const excess=Math.max(0,el.scrollWidth-el.clientWidth)
   const titles=[...el.querySelectorAll('h1')].filter(h=>h.getClientRects().length>0).map(h=>h.textContent)
   const overflow=[...el.querySelectorAll('button,input,select,textarea,table,section')].filter(node=>{
    const r=node.getBoundingClientRect();return r.width>0&&r.right>rect.right+4&& !node.closest('.neo-transaction-overlay') && !node.closest('[role=dialog]') && !node.closest('.hs-table-wrap,.ds-table-scroll,.soh-table-wrap,.fr-wide-table,.rp-table,.hr-table-scroll,.store-inventory-table-wrap')
   }).slice(0,8).map(node=>node.tagName+':'+String(node.className||'').slice(0,80))
   const header=el.querySelector('.axis-operational-header')
   let aligned=true
   if(header){
     const icon=header.querySelector('.axis-operational-icon'),copy=header.querySelector('.axis-operational-heading')
     const a=icon?.getBoundingClientRect(),b=copy?.getBoundingClientRect()
     aligned=!!a&&!!b&&a.right<=b.left+1&&a.top<=b.bottom&&a.bottom>=b.top
   }
   const queueLabels=[...el.querySelectorAll('.axis-operational-queue-copy strong')]
   const readable=queueLabels.every(node=>node.scrollWidth<=node.clientWidth+2&&node.scrollHeight<=node.clientHeight+2)
   return {excess,rootExcess:Math.max(0,document.documentElement.scrollWidth-innerWidth),titles,overflow,aligned,readable}
  })
  const entry={role:key,route,viewport:v.label,...metrics}
  evidence.push(entry)
  const ok=metrics.excess<=3 && metrics.rootExcess<=3 && metrics.aligned && metrics.readable
  if(!ok)failures.push(entry)
  if((capture&&v.label!=='tablet')||!ok)await page.screenshot({path:out+'/real-layout-'+key+'-'+route+'-'+v.label+'.png',animations:'disabled'}).catch(()=>{})
 }
 await page.setViewportSize({width:1440,height:900})
}

try {
 for(const key of selected){
  let ctx
  try{
   ctx=await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'})
   const page=await ctx.newPage();page.setDefaultTimeout(12000)
   const serverErrors=[],pageErrors=[],writes=[]
   page.on('pageerror',error=>pageErrors.push(String(error.message||error)))
   page.on('response',r=>{if(r.url().startsWith(origin+'/api/')&&r.status()>=500)serverErrors.push(new URL(r.url()).pathname+' '+r.status())})
   page.on('request',r=>{if(r.url().startsWith(origin+'/api/v1/')&&!['GET','HEAD','OPTIONS'].includes(r.method())&&!/\/auth\/login\/?$|\/verify-access\/?$/.test(new URL(r.url()).pathname))writes.push(new URL(r.url()).pathname)})
   await page.goto(origin+'/login')
   await page.getByLabel('Username or email',{exact:true}).fill('qa-layout-'+key)
   await page.getByLabel('Password',{exact:true}).fill(process.env.AXIS_BROWSER_CI_PASSWORD)
   const [session]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),page.getByRole('button',{name:'LOGIN',exact:true}).click()])
   assert.equal(session.status(),200)
   await page.locator('.neo-workspace,.neo-module-card').first().waitFor()
   if(await page.locator('.neo-module-card').count()){
    const title=['hr','payroll'].includes(key)?'Human Resources':key.startsWith('retail')?'Retail Operations':'Business Operations'
    await page.locator('.neo-module-card').filter({hasText:title}).first().click()
   }
   const main=page.locator('.neo-workspace');await main.waitFor()
   const home=await main.getAttribute('data-route');await settle(page,home)
   const all=await page.locator('.neo-nav-item').evaluateAll(ns=>ns.map(n=>n.getAttribute('data-route')).filter(Boolean))
   assert.ok(all.length,key+' has role navigation')
   // Role-sensitive workbenches are checked in every authorized role. Other
   // routes are visited once with their first authorized representative role;
   // every account's home is always checked, including separate retail roles.
   const sensitive=new Set(['dashboard','hr-dashboard','workflow-procure','workflow-stores','workflow-pay','housekeeping-centre','bar-pos','front-desk-reservations','retail-checkout','retail-returns','retail-performance','stock-on-hand','hr-payroll'])
   const routes=[home,...all.filter(route=>route!==home&&(sensitive.has(route)||!covered.has(route)))]
   for(const route of routes){
    try{
      const workspace=route===home?await settle(page,route):await nav(page,route)
      if(key==='chef'&&route==='kitchen-display'&&await page.getByLabel('Account password',{exact:true}).isVisible()){await page.getByLabel('Account password',{exact:true}).fill(process.env.AXIS_BROWSER_CI_PASSWORD);await page.getByRole('button',{name:'Access kitchen queue'}).click();await page.getByText('QA-KOT-ASSIGNED',{exact:true}).waitFor()}
      await verify(page,route,key,workspace,route===home||!covered.has(route))
      covered.add(route)
      console.log(key,route,'checked')
    }catch(error){
      failures.push({role:key,route,error:String(error.message||error)})
      await page.screenshot({path:out+'/real-layout-'+key+'-'+route+'-failure.png'}).catch(()=>{})
    }
   }
   // Confirm the redesigned Department details and inspection confirmations stay read-only.
   if(key==='housekeeping'){
     await nav(page,'housekeeping-centre')
     const awaiting=page.getByRole('row').filter({hasText:'201'}).getByRole('button',{name:'Open task',exact:true})
     await awaiting.click()
     const details=page.getByRole('region',{name:'Selected cleaning task'})
     await details.waitFor()
     const inspect=details.getByRole('button',{name:'Pass inspection',exact:true})
     assert.equal(await inspect.isDisabled(),true,'Physical checklist and evidence required')
     await details.getByLabel('Action note',{exact:true}).fill('Synthetic inspection evidence for visual testing only')
     for(const box of await details.getByRole('checkbox').all())await box.check()
     await inspect.click()
     await page.getByRole('alertdialog',{name:'Confirm physical inspection?'}).getByRole('button',{name:'Cancel',exact:true}).click()
     assert.equal(await inspect.isEnabled(),true,'Cancellation leaves the original evidence editable')
   }
   if(key==='engineering'){
     await nav(page,'maintenance-centre')
     await page.getByRole('button',{name:'Open',exact:true}).first().click()
     const details=page.getByRole('region',{name:'Selected department record'})
     await details.waitFor()
     await details.getByLabel('Next action').selectOption('assign')
     const assign=details.getByRole('button',{name:'Assign technician',exact:true})
     await assign.click()
     assert.equal(await page.getByRole('alertdialog',{name:'Assign technician?'}).count(),0,'Invalid fields never open confirmation')
     await details.getByLabel('Technician / contractor').fill('Synthetic technician')
     await details.getByLabel('Operational evidence / action note').fill('Synthetic assignment evidence for testing only')
     await assign.click()
     await page.getByRole('alertdialog',{name:'Assign technician?'}).getByRole('button',{name:'Cancel',exact:true}).click()
   }
   if(writes.length)failures.push({role:key,writes})
   if(serverErrors.length)failures.push({role:key,serverErrors})
   if(pageErrors.length)failures.push({role:key,pageErrors})
   console.log(key, routes.length+' workspaces',evidence.length+' layout checks so far')
   await writeFile(out+'/role-layout-audit-progress.json',JSON.stringify({roles:selected,routes:[...covered],evidence,failures},null,2))
  }catch(error){failures.push({role:key,error:String(error.message||error)})}
  finally{await ctx?.close().catch(()=>{});if(localBrowser){await browser.close().catch(()=>{});browser=await launch()}}
 }
}finally{
 await browser.close().catch(()=>{})
 await writeFile(out+'/role-layout-audit.json',JSON.stringify({roles:selected,routes:[...covered],evidence,failures},null,2))
}
console.log('Role audit:',selected.length,'roles,',covered.size,'distinct routes,',evidence.length,'viewport checks,',failures.length,'failures')
assert.deepEqual(failures,[],'Fix all overflow, route crashes and unexpected writes before release')
