// Browser rehearsal with synthetic property data only; no production requests.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const base='http://127.0.0.1:3000'
const dates=new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date())
const date=['year','month','day'].map(k=>dates.find(p=>p.type===k).value).join('-')
const offset=n=>new Date(Date.parse(date+'T12:00:00Z')+n*86400000).toISOString().slice(0,10)
const rooms=Array.from({length:15},(_,i)=>({id:'r'+(i+1),branch:'qa-property',number:String(101+i),floor:'1',room_type:'type-1',status:i===0?'occupied':'vacant',housekeeping_status:i===1?'dirty':'inspected',is_active:true}))
const guests=[{id:'g1',name:'Test Guest'},{id:'g2',name:'Arriving Guest'}]
const reservations=[
 {id:'stay',branch:'qa-property',reference:'RES-STAY',customer:'g1',room:'r1',arrival_date:offset(-1),departure_date:date,status:'checked_in',adults:2,children:0},
 {id:'arrive',branch:'qa-property',reference:'RES-ARR',customer:'g2',room:'r3',arrival_date:date,departure_date:offset(1),status:'reserved',adults:1,children:0},
 ...Array.from({length:35},(_,i)=>({id:'hist'+i,branch:'qa-property',reference:'HIST-'+i,customer:'legacy-unavailable',room:'r2',arrival_date:offset(-1),departure_date:date,status:'checked_out',adults:1,children:0}))
]
const folio={id:'f1',branch:'qa-property',reservation:'stay',status:'open',balance:null}
const summary={id:'f1',name:'RES-STAY · Test Guest',posted_balance:'15000.00',checkout_blockers:['Unpaid balance'],accommodation:'15000.00',pos:'0.00',applied:'0.00',payments:'0.00',pending_charges:'0.00',pending_payments:'0.00',unapplied_deposits:'0.00',pending_deposits:'0.00',pending_allocations:'0.00',missing_nights:0,nights:[],charges:[],deposits:[],settlements:[],status:'open',agreed_rate:'15000.00',overstay:false}
const permissions=['hospitality.add_room','hospitality.add_roomtype','hospitality.change_roomtype','hospitality.view_reservation','hospitality.view_room','hospitality.view_roomtype','hospitality.view_propertyguest','hospitality.view_guestfolio','hospitality.add_reservation','hospitality.change_reservation','hospitality.change_room','hospitality.add_guestfolio']
await mkdir('visual-artifacts',{recursive:true})
const browser=await chromium.launch({headless:true,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage','--single-process','--no-zygote']}:{})})
try{
 for(const role of ['Front Office Manager','Receptionist','Reservations Agent'].filter(r=>!process.env.AXIS_TEST_ROLE||r===process.env.AXIS_TEST_ROLE)){
  const agent=role==='Reservations Agent'
  for(const width of [1580,820,390].filter(w=>!process.env.AXIS_TEST_WIDTH||w===Number(process.env.AXIS_TEST_WIDTH))){
   const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce'})
   const identity={id:'qa-user',name:'Synthetic '+role,username:'visual-qa',role,branch_id:'qa-property',branch_name:'Test Property',employee_id:'qa-assigned-employee',is_staff:true,is_superuser:false,permissions:agent?permissions.filter(p=>!['hospitality.change_room','hospitality.change_reservation','hospitality.add_guestfolio','hospitality.view_guestfolio'].includes(p)):permissions}
   try{
    await context.addInitScript(identity=>{localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))},identity)
    const page=await context.newPage(),errors=[],writes=[]
    let billingOutage=false
    page.on('dialog',dialog=>{errors.push('Unexpected browser dialog: '+dialog.message());void dialog.dismiss()})
    page.on('pageerror',e=>errors.push(String(e)))
    await page.route('**/api/**',async route=>{
     const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
     if(billingOutage&&path.endsWith('/hospitality-accommodation-billing')){
      await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Synthetic billing outage'})})
      return
     }
     if(route.request().method()==='POST'&&path.endsWith('/hospitality-reservations')){
      writes.push({path,body:route.request().postDataJSON()})
      await route.fulfill({status:201,contentType:'application/json',body:JSON.stringify({id:'qa-new-reservation'})})
      return
     }
     if(route.request().method()==='POST'&&path.endsWith('/hospitality-guests/register')){
      writes.push({path,body:route.request().postDataJSON()})
      await route.fulfill({status:201,contentType:'application/json',body:JSON.stringify({id:'g2'})})
      return
     }
     const data=path.endsWith('/eligible-rates')?[{id:'rate-1',name:'Approved room only',gross:'118000.00',tax_rate:'18.00',nights:1,total:'118000.00'}]:path.endsWith('/auth/me')?identity:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'Test Property'}]:path.endsWith('/hospitality-rooms')?rooms:path.endsWith('/hospitality-room-types')?[{id:'type-1',branch:'qa-property',name:'Deluxe Double',is_active:true}]:path.endsWith('/availability')?rooms.slice(2):path.endsWith('/hospitality-reservations')?reservations:path.endsWith('/hospitality-guests')?guests:path.endsWith('/hospitality-folios')?[folio]:path.endsWith('/hospitality-accommodation-billing')?{folios:[summary],reservations:[],departures:[],plans:[],room_types:[]}:path.endsWith('/hospitality-front-office-reports')?{guests:[],rates:[],nationalities:[],totals:{stays:0,rooms:0,pax:0,nationality_missing:0}}:[]
     await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)})
    })
    await page.goto(base)
    await page.getByRole('button',{name:'+ New Reservation',exact:true}).waitFor()
    await page.locator('.axis-room-tile').first().waitFor()
    assert.equal(await page.locator('.axis-fo-metric').count(),5)
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),role+' '+width+' overflow')
    assert.ok(await page.getByText('Deluxe Double',{exact:true}).count()>0)
    assert.equal(await page.getByText('HIST-0',{exact:true}).count(),0)
    assert.equal(await page.getByRole('button',{name:'Quick Walk-In',exact:true}).count(),agent?0:1)
    await page.screenshot({path:'visual-artifacts/fo-operations-'+role.replaceAll(' ','-')+'-'+width+'.png',animations:'disabled'})
    // Calendar is a read-only projection. Starting a draft requires server
    // availability/rate verification even when the schedule looks empty.
    await page.getByRole('button',{name:'Reservation calendar',exact:true}).click()
    const calendar=page.getByRole('region',{name:'Scrollable room reservation schedule'})
    await calendar.waitFor()
    const calendarSection=page.getByRole('region',{name:'Reservation calendar'})
    await calendarSection.getByRole('button',{name:'7 days',exact:true}).click()
    assert.equal(await calendar.getByRole('columnheader').count(),8)
    await calendarSection.getByRole('button',{name:'30 days',exact:true}).click()
    assert.equal(await calendar.getByRole('columnheader').count(),31)
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),role+' '+width+' calendar overflow')
    await calendarSection.getByRole('button',{name:'14 days',exact:true}).click()
    await page.screenshot({path:'visual-artifacts/fo-calendar-'+role.replaceAll(' ','-')+'-'+width+'.png',animations:'disabled'})
    await calendar.getByRole('button',{name:'Start reservation draft for room 104 on '+offset(2),exact:true}).click()
    const calendarDraft=page.getByRole('dialog',{name:'New reservation',exact:true})
    await calendarDraft.waitFor()
    assert.equal(await calendarDraft.getByLabel('Arrival date',{exact:true}).inputValue(),offset(2))
    assert.equal(await calendarDraft.getByLabel('Departure date',{exact:true}).inputValue(),offset(3))
    assert.equal(await calendarDraft.getByRole('combobox',{name:/Available room/}).isDisabled(),true)
    assert.equal(await calendarDraft.getByRole('button',{name:'Save reservation',exact:true}).isDisabled(),true)
    assert.equal(writes.length,0)
    await calendarDraft.getByRole('button',{name:'Cancel booking',exact:true}).click()
    await page.locator('dialog.axis-system-dialog[open]').getByRole('button',{name:'Discard changes'}).click()
    await calendarDraft.waitFor({state:'hidden'})
    if(role==='Front Office Manager')await page.goBack()
    const statusToggle=page.getByRole('button',{name:'Room status',exact:true})
    await statusToggle.waitFor()
    if(await statusToggle.getAttribute('aria-pressed')!=='true')await statusToggle.click()
    await page.locator('.axis-room-tile').first().waitFor()
    await page.getByRole('button',{name:/All history/}).click()
    await page.getByText('HIST-0',{exact:true}).waitFor()
    assert.ok(await page.getByText('Guest record unavailable',{exact:true}).count()>0)
    await page.getByRole('button',{name:/Departures due/}).last().click()
    await page.getByText('RES-STAY',{exact:true}).waitFor()
    if(!agent){
     await page.getByText('UGX 15,000.00',{exact:true}).waitFor()
     // Financial clearance is reviewed through the actual billing workspace.
     const injectOutage=role==='Front Office Manager'&&width===1580
     if(injectOutage)billingOutage=true
     await page.getByRole('button',{name:'Review checkout',exact:true}).click()
     if(injectOutage){
      await page.getByRole('heading',{name:'Billing records unavailable'}).waitFor()
      assert.equal(await page.getByText('No open folios match.',{exact:true}).count(),0)
      billingOutage=false
      await page.getByRole('button',{name:'Retry billing records',exact:true}).click()
     }
     await page.getByRole('dialog').getByText('Unpaid balance',{exact:true}).waitFor()
     assert.ok(await page.locator('dialog[open]').evaluate(d=>d.matches(':modal')))
     await page.getByRole('dialog').getByRole('button',{name:'Close dialog'}).click()
     assert.equal(await page.getByRole('button',{name:'Confirm checkout & release room',exact:true}).count(),0)
     await page.goBack()
     await page.locator('.axis-room-tile').first().waitFor()
    }
    if(role==='Front Office Manager'){
     // Direct room actions open over the same dashboard instead of navigating or scrolling to a form.
     await page.locator('.axis-room-tile').nth(1).click()
     const boardPath=page.url()
     await page.getByRole('dialog').getByRole('button',{name:'Change condition / out of order'}).click()
     const conditionDialog=page.getByRole('dialog',{name:/Change condition/})
     await conditionDialog.waitFor()
     assert.equal(page.url(),boardPath)
     await conditionDialog.getByLabel('New condition').selectOption('clean')
     await conditionDialog.getByLabel('Reason').fill('Synthetic inspection evidence')
     await page.keyboard.press('Escape')
     const discard=page.locator('dialog.axis-system-dialog[open]')
     await discard.getByRole('button',{name:'Keep editing'}).click()
     assert.equal(await conditionDialog.getByLabel('Reason').inputValue(),'Synthetic inspection evidence')
     await page.keyboard.press('Escape')
     await page.locator('dialog.axis-system-dialog[open]').getByRole('button',{name:'Discard changes'}).click()
     await conditionDialog.waitFor({state:'hidden'})
     await page.getByRole('button',{name:'Room 104, Vacant · clean/inspected',exact:true}).click()
     await page.getByRole('dialog').getByRole('button',{name:'Assign pending arrival'}).click()
     const assignment=page.getByRole('dialog',{name:/Assign pending arrival/})
     await assignment.waitFor()
     await assignment.getByLabel('Pending arrival').selectOption('arrive')
     assert.equal(await assignment.getByLabel('Destination room').inputValue(),'r4')
     await assignment.getByRole('button',{name:'Close dialog'}).click()
    }
    await page.getByRole('button',{name:'Room 103, Vacant · clean/inspected',exact:true}).click()
    await page.getByRole('dialog').getByRole('button',{name:agent?'Reserve this room':'Walk-in for this room',exact:true}).click()
    const popup=page.getByRole('dialog',{name:agent?'New reservation':'Quick walk-in',exact:true})
    await popup.waitFor()
    assert.ok(await popup.evaluate(d=>{const b=d.getBoundingClientRect();return d.matches(':modal')&&b.x>=0&&b.y>=0&&b.right<=innerWidth+1&&b.bottom<=innerHeight+1}),role+' '+width+' modal fits viewport')
    assert.ok(await popup.getByRole('button',{name:'Save reservation'}).isVisible())
    await page.getByText('Preferred room 103.',{exact:false}).waitFor()
    await page.getByLabel('Departure date').fill(offset(1))
    await page.getByRole('button',{name:'Check availability',exact:true}).click()
    const preferred=page.getByRole('button',{name:'Room 103',exact:true})
    await preferred.waitFor()
    assert.equal(await preferred.getAttribute('aria-pressed'),'true')
    await page.screenshot({path:'visual-artifacts/fo-popup-'+role.replaceAll(' ','-')+'-'+width+'.png',animations:'disabled'})
    await popup.getByRole('button',{name:'+ Register guest',exact:true}).click()
    await popup.getByLabel('Guest name',{exact:true}).fill('Synthetic new guest')
    await popup.getByLabel('Contact number',{exact:true}).fill('not a phone')
    await popup.getByRole('button',{name:'Register guest',exact:true}).click()
    await popup.getByText(/Enter a valid Uganda phone number/).waitFor()
    assert.equal(writes.length,0,'Invalid contact must not post a guest')
    await popup.getByLabel('Contact number',{exact:true}).fill('+44 20 7946 0958')
    await popup.getByRole('button',{name:'Register guest',exact:true}).click()
    await popup.getByText('Guest registered to your property.',{exact:false}).waitFor()
    assert.equal(await popup.getByLabel('Property guest').inputValue(),'g2')
    await popup.getByLabel('Approved room rate').selectOption('rate-1')
    await popup.getByLabel('Guest agreement evidence').fill('Guest confirmed the advertised room rate')
    await popup.getByRole('button',{name:'Save reservation',exact:true}).click()
    await popup.waitFor({state:'hidden'})
    assert.equal(writes.length,2)
    assert.equal(writes[0].body.name,'Synthetic new guest')
    assert.equal(writes[0].body.phone,'+442079460958')
    assert.equal(writes[1].body.room,'r3')
    assert.equal(writes[1].body.customer,'g2')
    assert.equal(writes[1].body.rate_plan,'rate-1')
    assert.equal(writes[1].body.expected_gross,'118000.00')
    if(!agent)await page.getByRole('dialog',{name:'Reservation details'}).getByRole('button',{name:'Close dialog'}).click()
    if(role==='Front Office Manager'){
     const menu=page.getByRole('button',{name:'Open navigation',exact:true})
     if(await menu.isVisible())await menu.click()
     // Simulate a lazy workspace download stalling during a deployment. The
     // shell must offer a recovery action without automatically reloading.
     const roomNavigation=page.locator('.neo-sidebar .neo-nav-item[data-route="front-desk-rooms"]')
     if(width===1580){
      let unblock
      const blocked=new Promise(resolve=>{unblock=resolve})
      const chunk=/\/_next\/static\/chunks\/[^/]+\.js(?:\?|$)/
      const hold=async route=>{await blocked;await route.continue()}
      await page.route(chunk,hold)
      try{
       await roomNavigation.click()
       await page.getByRole('heading',{name:'Workspace is taking longer than expected'}).waitFor({timeout:20000})
       assert.ok(await page.getByRole('button',{name:'Reload application',exact:true}).isVisible())
      }finally{unblock();await page.unroute(chunk,hold)}
     }else await roomNavigation.click()
     await page.locator('.neo-workspace[data-route="front-desk-rooms"]').waitFor()
     const newRoom=page.getByRole('button',{name:'+ New room',exact:true})
     await newRoom.waitFor({timeout:10000}).catch(async e=>{console.log(await page.locator('body').innerText());throw e})
     assert.equal(await page.getByLabel('Room number',{exact:true}).count(),0)
     await newRoom.click()
     const master=page.getByRole('dialog',{name:'New room',exact:true})
     await master.getByLabel('Room number',{exact:true}).fill('999')
     await master.getByRole('button',{name:'Close dialog'}).click()
     await page.locator('dialog.axis-system-dialog[open]').getByRole('button',{name:'Discard changes'}).click()
     await master.waitFor({state:'hidden'})
     await page.getByRole('button',{name:'+ New room type',exact:true}).click()
     const roomType=page.getByRole('dialog',{name:'New room type'})
     assert.equal(await roomType.getByPlaceholder('Generated on save').inputValue(),'')
     assert.equal(await roomType.getByPlaceholder('Generated on save').getAttribute('required'),null)
     await roomType.getByLabel('Room type name').fill('QA Test room type')
     await page.keyboard.press('Escape')
     const discardType=page.locator('dialog.axis-system-dialog[open]')
     await discardType.waitFor()
     assert.ok(await discardType.evaluate(el=>el.matches(':modal')))
     await page.screenshot({path:'visual-artifacts/fo-system-discard-'+width+'.png',animations:'disabled'})
     await discardType.getByRole('button',{name:'Keep editing'}).click()
     assert.equal(await roomType.getByLabel('Room type name').inputValue(),'QA Test room type')
     await page.keyboard.press('Escape')
     await page.locator('dialog.axis-system-dialog[open]').getByRole('button',{name:'Discard changes'}).click()
     await roomType.waitFor({state:'hidden'})
    }
    assert.equal(await page.locator('dialog[open]').count(),0)
    assert.deepEqual(errors,[],role+' '+width)
    console.log('Front Office operations passed',role,width)
   }finally{await context.close()}
  }
 }
}finally{await browser.close()}
