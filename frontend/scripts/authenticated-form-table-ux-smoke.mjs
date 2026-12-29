// Actual Django + browser validation and saving using disposable fixtures only.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
if(process.env.AXIS_DISPOSABLE_BROWSER_CI!=='1'||!process.env.AXIS_BROWSER_CI_PASSWORD)throw new Error('Disposable browser CI only')
const origin='http://localhost:3000',password=process.env.AXIS_BROWSER_CI_PASSWORD
const launch=()=>chromium.launch({headless:true,timeout:30000,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage','--single-process','--no-zygote']}:{})})
let browser=await launch()
await mkdir('visual-artifacts',{recursive:true})
const failures=[]
async function login(username,workspace,viewport){
 const context=await browser.newContext({viewport})
 const page=await context.newPage();page.setDefaultTimeout(30000)
 page.on('response',r=>{if(r.url().startsWith(origin+'/api/')&&r.status()>=500)failures.push(new URL(r.url()).pathname+': '+r.status())})
 await page.goto(origin+'/login')
 await page.getByLabel('Username or email',{exact:true}).fill(username)
 await page.getByLabel('Password',{exact:true}).fill(password)
 const [session]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),page.getByRole('button',{name:'LOGIN',exact:true}).click()])
 assert.equal(session.status(),200)
 await page.getByRole('button',{name:'Operating workspace'}).filter({hasText:workspace}).waitFor()
 return {context,page}
}
let active
try{
 for(const [username,workspace,suffix,viewport] of [
  ['qa-hotel-controller','Hotel','Hotel',{width:1280,height:900}],
  ['qa-retail-controller','Market','Retail',{width:390,height:844}]
 ]){
  active=await login(username,workspace,viewport)
  const p=active.page
  await p.goto(origin+'/admin/units')
  await p.getByRole('heading',{name:'Units & Conversions'}).waitFor()
  await p.getByRole('button',{name:'New unit',exact:true}).click()
  const form=p.getByRole('dialog',{name:'New Unit',exact:true})
  await form.waitFor()
  let posts=0
  p.on('request',req=>{if(req.method()==='POST'&&/\/units\/?$/.test(new URL(req.url()).pathname))posts++})
  await form.getByRole('button',{name:'Save',exact:true}).click()
  await form.getByText('Review the highlighted fields before continuing.',{exact:false}).waitFor()
  const name=form.getByRole('textbox',{name:'Unit name',exact:true}),abbr=form.getByRole('textbox',{name:'Abbreviation',exact:true})
  assert.equal(await name.getAttribute('aria-invalid'),'true')
  assert.equal(await abbr.getAttribute('aria-invalid'),'true')
  assert.equal(posts,0,'blank form never posts')
  await name.fill('Synthetic UX '+suffix+' Unit')
  await form.getByRole('button',{name:'Save',exact:true}).click()
  assert.equal(await abbr.getAttribute('aria-invalid'),'true')
  assert.equal(posts,0,'missing abbreviation never posts')
  assert.equal(await name.inputValue(),'Synthetic UX '+suffix+' Unit')
  await form.getByText('Unsaved changes',{exact:true}).waitFor()
  await p.screenshot({path:'visual-artifacts/real-form-validation-'+suffix.toLowerCase()+'.png',fullPage:true})
  await form.getByRole('button',{name:'Cancel',exact:true}).click()
  const discard=p.locator('dialog.axis-system-dialog[open]')
  await discard.getByRole('button',{name:'Keep editing'}).click()
  await discard.waitFor({state:'hidden'})
  assert.equal(await name.inputValue(),'Synthetic UX '+suffix+' Unit','declining discard retains draft')
  await abbr.fill(suffix==='Hotel'?'qa-hu':'qa-ru')
  const [result]=await Promise.all([p.waitForResponse(r=>/\/units\/?$/.test(new URL(r.url()).pathname)&&r.request().method()==='POST'),form.getByRole('button',{name:'Save',exact:true}).click()])
  assert.equal(result.status(),201)
  assert.equal(posts,1)
  await form.waitFor({state:'hidden'})
  await p.getByText('Synthetic UX '+suffix+' Unit',{exact:true}).first().waitFor()
  await p.goto(origin+'/workspace/departments')
  const search=p.getByLabel('Search Departments',{exact:true})
  await search.waitFor()
  await p.getByText('Synthetic Cost Control',{exact:true}).first().waitFor()
  await search.fill('no such synthetic department')
  await p.getByText('No matching records',{exact:true}).waitFor()
  await p.getByRole('button',{name:'Clear filters',exact:true}).click()
  await p.getByRole('button',{name:'Open record Synthetic Cost Control',exact:true}).waitFor()
  await p.getByRole('button',{name:'Open record Synthetic Cost Control',exact:true}).click()
  await p.getByRole('dialog').waitFor()
  console.log('Actual '+workspace+' unit validation, save and department register passed.')
  if(suffix==='Hotel'){
   await p.goto(origin+'/admin/articles/catalogue')
   await p.getByRole('button',{name:'Add quotation',exact:true}).waitFor()
   await p.getByRole('button',{name:'Add quotation',exact:true}).click()
   const quote=p.getByRole('dialog',{name:'New Supplier Quotation',exact:true})
   await quote.waitFor()
   let quotePosts=0
   p.on('request',req=>{if(req.method()==='POST'&&/\/supplier-item-prices\/?$/.test(new URL(req.url()).pathname))quotePosts++})
   const supplier=quote.getByLabel('Search Supplier',{exact:true})
   await supplier.fill('Unlisted vendor typed by mistake')
   await quote.getByRole('button',{name:'Continue',exact:true}).click()
   await quote.getByText('Select a value from the available options.',{exact:true}).waitFor()
   assert.equal(await supplier.getAttribute('aria-invalid'),'true')
   assert.equal(quotePosts,0)
   await supplier.fill('Synthetic procurement supplier')
   await quote.getByRole('button',{name:'Continue',exact:true}).click()
   const price=quote.getByRole('spinbutton',{name:'Quoted unit price',exact:true})
   await price.waitFor()
   await quote.getByRole('button',{name:'Continue',exact:true}).click()
   assert.equal(await price.getAttribute('aria-invalid'),'true')
   assert.equal(quotePosts,0,'blank quotation price is not silently treated as zero')
   await quote.getByRole('button',{name:'Cancel',exact:true}).click()
   await p.locator('dialog.axis-system-dialog[open]').getByRole('button',{name:'Discard changes'}).click()
   await quote.waitFor({state:'hidden'})
   console.log('Actual Hotel quotation validation passed without posting.')
  }
  await active.context.close();active=undefined;if(process.env.AXIS_TEST_CHROMIUM){await browser.close();browser=await launch()}
 }
 assert.deepEqual(failures,[])
 console.log('Real browser shared form UX: required field labels, no blank POST, unsaved discard decline, actual Hotel and Supermarket unit save, register search/reset/open, invalid supplier and blank quotation price passed.')
}catch(error){if(active)await active.page.screenshot({path:'visual-artifacts/real-form-ux-failure.png',fullPage:true}).catch(()=>{});throw error}finally{if(active)await active.context.close();await browser.close()}
