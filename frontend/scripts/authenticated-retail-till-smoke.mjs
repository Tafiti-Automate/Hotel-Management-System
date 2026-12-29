// Actual browser + disposable authenticated backend, no payment postings.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
if(process.env.AXIS_DISPOSABLE_BROWSER_CI!=='1'||!process.env.AXIS_BROWSER_CI_PASSWORD)throw new Error('Disposable browser CI only')
const origin='http://localhost:3000',password=process.env.AXIS_BROWSER_CI_PASSWORD
const browser=await chromium.launch(process.env.AXIS_CHROMIUM_EXECUTABLE?{headless:true,executablePath:process.env.AXIS_CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--single-process','--no-zygote']}:{headless:true})
const failures=[]
async function login(username,viewport){
 const ctx=await browser.newContext({viewport})
 const page=await ctx.newPage();page.setDefaultTimeout(35000)
 page.on('response',r=>{if(r.url().startsWith(origin+'/api/')&&r.status()>=500)failures.push(new URL(r.url()).pathname+': '+r.status())})
 page.on('pageerror',e=>failures.push(e.message))
 await page.goto(origin+'/login')
 await page.getByLabel('Username or email',{exact:true}).fill(username)
 await page.getByLabel('Password',{exact:true}).fill(password)
 const [session]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),page.getByRole('button',{name:'LOGIN',exact:true}).click()])
 assert.equal(session.status(),200)
 return page
}
try{
 await mkdir('visual-artifacts',{recursive:true})
 const cashier=await login('qa-retail-till-cashier',{width:390,height:844})
 await cashier.getByRole('heading',{name:'POS',exact:true}).waitFor()
 await cashier.getByText('Awaiting reconciliation.',{exact:true}).waitFor()
 await cashier.getByRole('button',{name:'Close till',exact:true}).click()
 const closeDialog=cashier.getByRole('dialog',{name:'Count and close till'})
 assert.equal(await closeDialog.getByLabel('Physical closing count').inputValue(),'')
 assert(await closeDialog.getByRole('button',{name:'Review closing count',exact:true}).isDisabled())
 assert(await cashier.getByRole('button',{name:/Confirm cash sale/}).isDisabled())
 await cashier.screenshot({path:'visual-artifacts/real-retail-overdue-till.png',fullPage:true})
 await closeDialog.getByLabel('Physical closing count').fill('1999000')
 await closeDialog.getByRole('button',{name:'Review closing count',exact:true}).click()
 const confirm=cashier.getByRole('alertdialog',{name:'Close till'})
 await confirm.getByRole('button',{name:'Close till',exact:true}).click()
 await closeDialog.waitFor({state:'hidden'})
 await cashier.getByText('Previous till variance requires independent manager review before another till can be opened.',{exact:true}).waitFor()
 const manager=await login('qa-retail-till-manager',{width:1440,height:900})
 await manager.getByRole('heading',{name:'Till closing & reconciliation'}).waitFor()
 const panel=manager.getByRole('region',{name:'Till closing and reconciliation'})
 await panel.getByText('Variance review required',{exact:true}).waitFor()
 await panel.getByRole('button',{name:'Review variance',exact:true}).click()
 const review=manager.getByRole('dialog',{name:'Review cash variance'})
 await review.getByLabel('Investigation and resolution').fill('Verified synthetic shortage and documented follow-up.')
 await review.getByRole('button',{name:'Record variance review'}).click()
 await panel.getByText('Independent variance review recorded.',{exact:true}).waitFor()
 await panel.getByLabel('Outlet',{exact:true}).selectOption({label:'Synthetic till sales floor · Midnight cutoff'})
 await panel.getByLabel('Enable scheduled hours').check()
 await panel.getByLabel('Open at').fill('08:00')
 await panel.getByLabel('Close at').fill('22:00')
 await panel.getByRole('button',{name:'Save hours',exact:true}).click()
 await manager.getByRole('alertdialog',{name:'Set outlet trading hours'}).getByRole('button',{name:'Save trading hours'}).click()
 await panel.getByText('Trading hours saved for new tills.',{exact:true}).waitFor()
 await panel.getByText('No open tills or unresolved new variances in this property.',{exact:true}).waitFor()
 await panel.screenshot({path:'visual-artifacts/real-retail-till-control.png'})
 assert.deepEqual(failures,[])
 console.log('Actual authenticated cashier: old till locked, physical count required, variance recorded. Manager: independent review and outlet hours saved.')
}finally{await browser.close()}
