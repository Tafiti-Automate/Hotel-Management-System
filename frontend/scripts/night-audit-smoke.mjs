// Isolated browser acceptance with synthetic API responses; no live data.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir,readFile} from 'node:fs/promises'
const base='http://127.0.0.1:3000'
const date='2026-12-29', next='2026-12-30'
const register=rows=>({count:rows.length,shown:rows.length,rows})
const advanced={schema:1,revenue_centres:register([{id:'accommodation',name:'Accommodation',gross:'118000.00',net:'100000.00',tax:'18000.00',refunds:'0.00'}]),department_revenue:register([{code:'ROOM',name:'Accommodation',net:'100000.00'}]),unallocated_revenue:'0.00',outstanding_folios:register([{id:'folio-a',reference:'QA-STAY',charges:'118000.00',settlements:'0.00',balance:'118000.00',unapplied_advance:'0.00'}]),stay_exceptions:register([{id:'reservation-x',reference:'QA-PENDING-ARRIVAL',kind:'arrival_pending',arrival:date,departure:next,reason:'Verify possible no-show'}]),pending_journals:register([]),cashier_shifts:register([{id:'shift-a',outlet:'QA Bar',cashier:'QA-CASHIER',opened_at:date+'T07:00:00+03:00',closed_at:null,opening_float:'100.00',cash_sales:'0.00',refunds:'0.00',advances:'0.00',expected:'100.00',counted:null,variance:null,status:'open_at_cutoff',note:''}]),shortage:'0.00',overage:'0.00',no_show_candidates:1,overstay_candidates:0,digest:'fixture'}
const report={business_date:date,next_audit_date:date,status:'open',can_submit:false,fingerprint:'a'.repeat(64),blockers:['1 unresolved reserved arrival(s) at cutoff; review possible no-shows.'],accommodation_gross:'118000.00',accommodation_net:'100000.00',pos_net:'0.00',pos_cash_sales:'0.00',pos_electronic_sales:'0.00',pos_account_sales:'0.00',pos_refunds:'0.00',room_charge_subset:'0.00',output_tax:'18000.00',deposits_received:'0.00',deposit_applications:'0.00',bank_folio_receipts:'0.00',guest_receivables_at_cutoff:'118000.00',guest_advances_at_cutoff:'0.00',gl_debit:'118000.00',gl_credit:'118000.00',gl_revenue:'100000.00',posted_journals:1,arrivals:1,departures:0,inhouse_count:1,occupancy:[{reservation:'QA-STAY',current_room:'101'}],outlets:[],advanced,notice:'Synthetic native audit evidence.'}
const clean={...report,can_submit:true,blockers:[],advanced:{...advanced,stay_exceptions:register([]),cashier_shifts:register([]),no_show_candidates:0}}
const entry={id:'record-1',date,status:'submitted',prepared_by:'qa-finance',closed_by:'',evidence:'Verified local QA reconciliation',review_note:'',snapshot:clean}
const browser=await chromium.launch({headless:true,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}:{})})
await mkdir('visual-artifacts',{recursive:true})
try{
 for(const [role,width] of [['Front Office Manager',390],['Financial Manager',1440],['General Manager',390]]){
  const context=await browser.newContext({viewport:{width,height:900},acceptDownloads:true,reducedMotion:'reduce'})
  const identity={id:'qa-user',name:'Synthetic '+role,username:'qa-user',role,branch_id:'qa-property',branch_name:'QA Hotel',employee_id:'qa-assigned',is_staff:true,is_superuser:false,permissions:['hospitality.view_reservation','hospitality.view_room','hospitality.view_guestfolio','hospitality.view_roomtype']}
  await context.addInitScript(user=>{localStorage.setItem('hms_user',JSON.stringify(user));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))},identity)
  const page=await context.newPage(),errors=[],writes=[]
  let current=role==='General Manager'?clean:report,history=role==='General Manager'?[entry]:[]
  page.on('pageerror',error=>errors.push(String(error)))
  page.on('dialog',dialog=>{errors.push('Unexpected browser dialog: '+dialog.message());void dialog.dismiss()})
  try{
   await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url()),path=url.pathname.replace(/\/$/,'')
    const respond=(data,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(data)})
    if(path.endsWith('/hospitality-night-audit')){
     if(route.request().method()==='POST'){
      const body=route.request().postDataJSON();writes.push(body)
      if(body.action==='submit'){history=[entry];return respond(entry,201)}
      if(body.action==='close'){history=[{...entry,status:'closed',closed_by:'qa-manager',review_note:body.note}];current={...clean,business_date:next,next_audit_date:next,can_submit:false,blockers:['Only a completed local business date can be audited.']};return respond(history[0])}
      return respond({detail:'Unauthorized synthetic action'},403)
     }
     return respond({report:current,history,date_control:{local_date:next,next_audit_date:current.business_date,last_closed_date:history[0]?.status==='closed'?date:null,completed_dates_due:current.business_date===date?1:0,status:history[0]?.status==='submitted'?'submitted':'due',transaction_dating:'local_calendar'}})
    }
    return respond(path.endsWith('/auth/me')?identity:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'QA Hotel'}]:[])
   })
   await page.goto(base)
   const launcher=page.locator('.neo-module-card').filter({hasText:'Business Operations'})
   await Promise.race([page.locator('.neo-workspace').waitFor(),launcher.waitFor()])
   if(await launcher.isVisible())await launcher.click()
   await page.locator('.neo-workspace').waitFor()
   const openNav=page.getByRole('button',{name:'Open navigation',exact:true})
   if(await openNav.isVisible())await openNav.click()
   const nav=page.locator('.neo-sidebar .neo-nav-item[data-route="hotel-night-audit"]')
   if(!await nav.isVisible())await page.getByRole('button',{name:'Hotel billing',exact:true}).click()
   await nav.click()
   await page.getByRole('heading',{name:'Hotel Night Audit',exact:true}).waitFor()
   await page.getByRole('region',{name:'Business date controls'}).waitFor()
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'audit page overflow')
   const tabs=page.getByRole('group',{name:'Night Audit workspaces'})
   if(role==='Front Office Manager'){
    assert.equal(await page.getByRole('button',{name:'Submit night audit',exact:true}).count(),0)
    await tabs.getByRole('button',{name:/Exceptions/}).click()
    await page.getByText('QA-PENDING-ARRIVAL',{exact:true}).waitFor()
    await tabs.getByRole('button',{name:'Revenue centres',exact:true}).click()
    await page.getByRole('heading',{name:'Posted GL revenue by reporting department'}).waitFor()
    await tabs.getByRole('button',{name:'Cashier shifts',exact:true}).click()
    await page.getByText(/QA-CASHIER/).waitFor()
    await tabs.getByRole('button',{name:'Outstanding folios',exact:true}).click()
    await page.getByText('QA-STAY',{exact:true}).waitFor()
    const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:'Management report (CSV)'}).click()])
    const csv=await readFile(await download.path(),'utf8')
    assert.ok(csv.includes('"Physical count","","UGX"'))
    assert.ok(csv.includes('QA-PENDING-ARRIVAL'))
    assert.equal(writes.length,0)
   }else if(role==='Financial Manager'){
    assert.equal(await page.getByRole('button',{name:'Submit night audit',exact:true}).isDisabled(),true)
    current=clean
    await page.getByRole('button',{name:'Refresh',exact:true}).click()
    const submit=page.getByRole('button',{name:'Submit night audit',exact:true})
    await submit.click()
    const dialog=page.getByRole('dialog',{name:'Submit completed-date reconciliation'})
    const send=dialog.getByRole('button',{name:'Submit for review',exact:true})
    assert.equal(await send.isDisabled(),true)
    await dialog.getByLabel('Reconciliation evidence').fill('Reviewed synthetic native and ledger evidence')
    await send.click()
    await dialog.waitFor({state:'hidden'})
    await page.getByRole('button',{name:'Open submitted review'}).waitFor()
    assert.equal(writes.length,1);assert.equal(writes[0].action,'submit')
    assert.equal(writes[0].fingerprint,clean.fingerprint)
    assert.equal(await page.getByRole('button',{name:'Approve & close date'}).count(),0)
   }else{
    await page.getByRole('button',{name:'Open submitted review'}).click()
    const dialog=page.getByRole('dialog',{name:'Independent night audit review'})
    const close=dialog.getByRole('button',{name:'Approve & close date'})
    assert.equal(await close.isDisabled(),true)
    await dialog.getByLabel('Independent management sign-off').fill('Independent synthetic review evidence')
    assert.ok(await dialog.evaluate(d=>d.matches(':modal')&&d.getBoundingClientRect().right<=innerWidth+1))
    await close.click()
    await dialog.waitFor({state:'hidden'})
    await page.getByRole('region',{name:'Business date controls'}).getByText(next,{exact:true}).first().waitFor()
    assert.equal(writes.length,1);assert.equal(writes[0].action,'close')
    await tabs.getByRole('button',{name:'Audit history'}).click()
    await page.getByRole('button',{name:'View report'}).click()
    await page.getByText('Viewing Closed snapshot for '+date+'. Current operations are not changed.',{exact:false}).waitFor()
   }
   await page.screenshot({path:'visual-artifacts/night-audit-'+role.replaceAll(' ','-')+'-'+width+'.png',animations:'disabled'})
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'audit overflow after interaction')
   assert.deepEqual(errors,[])
   console.log('Night audit browser acceptance passed',role,width)
  }finally{await context.close()}
 }
}finally{await browser.close()}
