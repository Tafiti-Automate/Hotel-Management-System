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
const permissions=['hospitality.view_reservation','hospitality.view_room','hospitality.view_roomtype','hospitality.view_propertyguest','hospitality.view_guestfolio','hospitality.add_reservation','hospitality.change_reservation','hospitality.change_room','hospitality.add_guestfolio']
await mkdir('visual-artifacts',{recursive:true})
const browser=await chromium.launch({headless:true,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}:{})})
try{
 for(const role of ['Front Office Manager','Receptionist','Reservations Agent']){
  const agent=role==='Reservations Agent'
  for(const width of [1580,820,390]){
   const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce'})
   const identity={id:'qa-user',name:'Synthetic '+role,username:'visual-qa',role,branch_id:'qa-property',branch_name:'Test Property',employee_id:'qa-assigned-employee',is_staff:true,is_superuser:false,permissions:agent?permissions.filter(p=>!['hospitality.change_room','hospitality.change_reservation','hospitality.add_guestfolio','hospitality.view_guestfolio'].includes(p)):permissions}
   try{
    await context.addInitScript(identity=>{localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))},identity)
    const page=await context.newPage(),errors=[]
    page.on('pageerror',e=>errors.push(String(e)))
    await page.route('**/api/**',async route=>{
     const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
     const data=path.endsWith('/auth/me')?identity:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'Test Property'}]:path.endsWith('/hospitality-rooms')?rooms:path.endsWith('/hospitality-room-types')?[{id:'type-1',branch:'qa-property',name:'Deluxe Double',is_active:true}]:path.endsWith('/availability')?rooms.slice(2):path.endsWith('/hospitality-reservations')?reservations:path.endsWith('/hospitality-guests')?guests:path.endsWith('/hospitality-folios')?[folio]:path.endsWith('/hospitality-accommodation-billing')?{folios:[summary],reservations:[],departures:[],plans:[],room_types:[]}:path.endsWith('/hospitality-front-office-reports')?{guests:[],rates:[],nationalities:[],totals:{stays:0,rooms:0,pax:0,nationality_missing:0}}:[]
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
    await page.getByRole('button',{name:/All history/}).click()
    await page.getByText('HIST-0',{exact:true}).waitFor()
    assert.ok(await page.getByText('Guest record unavailable',{exact:true}).count()>0)
    await page.getByRole('button',{name:/Departures due/}).last().click()
    await page.getByText('RES-STAY',{exact:true}).waitFor()
    if(!agent){
     await page.getByText('UGX 15,000.00',{exact:true}).waitFor()
     // Financial clearance is reviewed through the actual billing workspace.
     await page.getByRole('button',{name:'Review checkout',exact:true}).click()
     await page.getByText('Unpaid balance',{exact:true}).waitFor()
     assert.equal(await page.getByRole('button',{name:'Confirm checkout & release room',exact:true}).count(),0)
     await page.goBack()
     await page.locator('.axis-room-tile').first().waitFor()
    }
    await page.getByRole('button',{name:'Room 103, Vacant · clean/inspected',exact:true}).click()
    await page.getByRole('dialog').getByRole('button',{name:agent?'Reserve this room':'Walk-in for this room',exact:true}).click()
    await page.getByRole('heading',{name:agent?'New reservation':'Quick walk-in',exact:true}).waitFor()
    await page.getByText('Preferred room 103.',{exact:false}).waitFor()
    await page.getByLabel('Departure date').fill(offset(1))
    await page.getByRole('button',{name:'Check availability',exact:true}).click()
    const preferred=page.getByRole('button',{name:'Room 103',exact:true})
    await preferred.waitFor()
    assert.equal(await preferred.getAttribute('aria-pressed'),'true')
    assert.deepEqual(errors,[],role+' '+width)
    console.log('Front Office operations passed',role,width)
   }finally{await context.close()}
  }
 }
}finally{await browser.close()}
