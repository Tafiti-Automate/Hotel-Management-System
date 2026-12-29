// Exercise production routes with synthetic records; absolutely no writes to a live backend.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const base='http://127.0.0.1:3000'
const browser=await chromium.launch({headless:true,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}:{})})
await mkdir('visual-artifacts',{recursive:true})
const rooms=Array.from({length:15},(_,i)=>({id:'qa-room-'+i,branch:'qa-property',number:String(101+i),floor:'1',room_type:'qa-type',status:'vacant',housekeeping_status:'inspected',is_active:true}))
async function fixture(width,mode){
 const context=await browser.newContext({viewport:{width,height:900},hasTouch:width<500,isMobile:width<500})
 const admin=mode==='admin'
 const permissions=['hospitality.view_room','hospitality.view_roomtype','hospitality.view_reservation',...(mode==='edit'?['hospitality.change_room','hospitality.change_roomtype']:[])]
 const identity={id:'qa-'+mode,name:'Synthetic '+mode,username:'qa-'+mode,role:admin?'System Administrator':'Front Office Manager',employee_id:'qa-employee',branch_id:'qa-property',branch_name:'QA Property',is_staff:true,is_superuser:admin,permissions:admin?[]:permissions}
 await context.addInitScript(identity=>{localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))},identity)
 const page=await context.newPage()
 let writes=0
 await page.route('**/api/**',route=>{
  const path=new URL(route.request().url()).pathname.replace(/\/$/,'')
  if(!['GET','HEAD','OPTIONS'].includes(route.request().method()) && /\/(hospitality-rooms|hospitality-room-types|stores)(\/|$)/.test(path))writes++
  const data=path.endsWith('/auth/me')?identity:path.endsWith('/api/session')?{authenticated:true}:path.endsWith('/branches')?[{id:'qa-property',name:'QA Property'}]:path.endsWith('/hospitality-rooms')?rooms:path.endsWith('/hospitality-room-types')?[{id:'qa-type',branch:'qa-property',code:'DLX',name:'Deluxe Double',capacity:2,is_active:true}]:path.endsWith('/stores')?[{id:'qa-store',branch:'qa-property',name:'QA Central Store',is_active:true}]:[]
  return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)})
 })
 return {context,page,writes:()=>writes}
}
async function navigate(page,route){
 await page.goto(base)
 const launcher=page.locator('.neo-module-card').filter({hasText:'Business Operations'})
 await Promise.race([page.locator('.neo-workspace').waitFor(),launcher.waitFor()])
 if(await launcher.isVisible())await launcher.click()
 await page.locator('.neo-workspace').waitFor()
 if(await page.locator('.neo-workspace').getAttribute('data-route')===route)return
 const menu=page.getByRole('button',{name:'Open navigation',exact:true})
 if(await menu.isVisible())await menu.click()
 const nav=page.locator('.neo-sidebar .neo-nav-item[data-route="'+route+'"]')
 if(route==='locations' && !(await nav.count())){
  // Historical direct register remains authorized to the system administrator.
  await page.evaluate(()=>{history.pushState({},'','/admin/stores');dispatchEvent(new PopStateEvent('popstate'))})
 }else await nav.click()
 await page.locator('.neo-workspace[data-route="'+route+'"]').waitFor()
}
try{
 for(const width of [1440,390]){
  const {context,page,writes}=await fixture(width,'edit')
  try{
   await navigate(page,'front-desk-rooms')
   const edit=page.getByRole('button',{name:'Edit room 101',exact:true})
   await edit.waitFor()
   assert.equal((await edit.innerText()).trim(),'','Row actions have no repeated visible label')
   assert.equal(await edit.getAttribute('title'),'Edit room 101')
   assert.ok(await edit.locator('svg[data-axis-icon="edit"]').isVisible())
   assert.ok((await edit.boundingBox()).width >= (width===390?44:32))
   await edit.focus()
   await page.keyboard.press('Enter')
   const dialog=page.getByRole('dialog',{name:'Edit room',exact:true})
   await dialog.waitFor()
   assert.equal(await dialog.getByLabel('Room number').inputValue(),'101')
   await page.keyboard.press('Escape')
   await page.getByRole('button',{name:'Discard changes'}).click()
   await dialog.waitFor({state:'hidden'})
   await page.getByRole('button',{name:'Edit room type Deluxe Double'}).click()
   await page.getByRole('dialog',{name:'Edit room type',exact:true}).waitFor()
   await page.keyboard.press('Escape')
   await page.getByRole('button',{name:'Discard changes'}).click()
   assert.equal(writes(),0)
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2))
   await page.screenshot({path:'visual-artifacts/row-actions-rooms-'+width+'.png',animations:'disabled'})
  }finally{await context.close()}
 }
 const readOnly=await fixture(1440,'readonly')
 try{
  await navigate(readOnly.page,'front-desk-rooms')
  await readOnly.page.getByText('Deluxe Double',{exact:true}).first().waitFor()
  assert.equal(await readOnly.page.getByRole('button',{name:/^Edit room/}).count(),0)
 }finally{await readOnly.context.close()}
 const {context,page,writes}=await fixture(1440,'admin')
 try{
  await navigate(page,'locations')
  const more=page.getByRole('button',{name:'More actions for QA Central Store'})
  await more.waitFor()
  await more.click()
  const menu=page.getByRole('group',{name:'More actions for QA Central Store'})
  await menu.waitFor()
  assert.ok(await menu.evaluate(el=>el.matches(':popover-open')))
  assert.equal(await more.getAttribute('aria-expanded'),'true')
  await page.screenshot({path:'visual-artifacts/row-actions-overflow.png',animations:'disabled'})
  await page.keyboard.press('Escape')
  await menu.waitFor({state:'hidden'})
  assert.ok(await more.evaluate(el=>el===document.activeElement))
  await more.click()
  await menu.getByRole('button',{name:'Deactivate or delete'}).click()
  const confirm=page.getByRole('alertdialog')
  await confirm.getByText('Delete record?',{exact:true}).waitFor()
  await confirm.getByRole('button',{name:'Keep record',exact:true}).click()
  assert.equal(writes(),0,'Cancelling never calls the destructive endpoint')
 }finally{await context.close()}
 console.log('Row actions: desktop/mobile edit, permission visibility, overflow menu, keyboard, cancellation passed.')
}finally{await browser.close()}
