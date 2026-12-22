// Test real authenticated screens against synthetic API responses only.
// No client logins, live database, cash receipt, or stock mutation is performed.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const base='http://127.0.0.1:3000',out='visual-artifacts'
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true})
const roles=['Cashier','Cost Controller']
const modules=['core','retail_catalogue','retail_checkout','retail_returns','retail_analytics','retail_devices']
const store={id:'qa-outlet',name:'North Market'}
const date=new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
const products=[
 {id:'rice',name:'Rice 1 kg',sku:'000001',brand:'',unit:'Bag',factor:'1',weighted:false,barcodes:['000001'],stock_base:'25',available_packs:'25',active:true,conversion_ok:true,requires_fefo:false,fefo_enabled:false,price:{id:'price1',retail_price:'4500.00',effective_date:date,wholesale_price:null,wholesale_minimum:null,tax_category:'standard',tax_rate:'0'},estimated_pack_cost:'2800'},
 {id:'milk',name:'Fresh milk 500 ml',sku:'000002',brand:'',unit:'Pack',factor:'1',weighted:false,barcodes:['000002'],stock_base:'10',available_packs:'10',active:true,conversion_ok:true,requires_fefo:true,fefo_enabled:false,price:{id:'price2',retail_price:'2500.00',effective_date:date,wholesale_price:null,wholesale_minimum:null,tax_category:'standard',tax_rate:'0'},estimated_pack_cost:'1500'},
 {id:'soap',name:'Household laundry soap 1 kg',sku:'000003',brand:'',unit:'Piece',factor:'1',weighted:false,barcodes:['000003'],stock_base:'8',available_packs:'8',active:true,conversion_ok:true,requires_fefo:false,fefo_enabled:false,price:{id:'price3',retail_price:'8000.00',effective_date:date,wholesale_price:null,wholesale_minimum:null,tax_category:'standard',tax_rate:'0'},estimated_pack_cost:'5500'},
]
const till={id:'qa-till',store:store.id,status:'open',business_date:date,opening_float:'50000',registered_cash_sales:'0',expected_cash:'50000',closing_count:null,variance:null}
const report={stores:[store],start:date,end:date,transactions:12,gross:'220000',refunds:'10000',net_revenue:'210000',net_tax:'0',cogs:'145000',gross_profit:'65000',gross_margin:'30.95',average_basket:'17500',days:[{date,gross:'220000',refunds:'10000',transactions:12}],posting:[],stock_value:'5500000',unvalued_balances:0,expired_lots:1,near_expiry_lots:2,expiry_rows:[{item:'Milk 500 ml',store:store.name,batch:'M1',expiry:date,remaining:'2'}],notice:'Synthetic operational records for UI tests',cashiers:[{id:'qa-cashier',name:'Synthetic cashier',transactions:12,gross:'220000',refunds:'10000',net_cash:'210000'}],outlets:[{...store,transactions:12,gross:'220000',refunds:'10000',net_cash:'210000'}],products:[{id:'rice',sku:'000001',name:'Rice 1 kg',gross:'45000',base_quantity:'10'}],categories:[{name:'Groceries',gross:'45000'}],product_notice:'Gross sales before returns'}
try {
 for(const role of roles){
  for(const viewport of [{width:1440,height:900,label:'desktop'},{width:390,height:844,label:'mobile'}]){
   const context=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
   try{
    const identity={id:'qa-retail-'+role,username:'qa-retail',name:'Retail QA',role,branch_id:'qa-property',branch_name:'Test Retail Property',is_staff:true,is_superuser:false,deployment_profile:'retail_preview',industry_modules:modules,permissions:['inventory.view_item','inventory.view_category']}
    await context.addInitScript(({identity})=>{
     localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()));localStorage.setItem('hms_appearance',JSON.stringify({mode:'light',accentName:'Emerald',density:'Airy'}))
    },{identity})
    const page=await context.newPage();let cashWrites=0,browserDialogs=0
    page.on('dialog',async dialog=>{browserDialogs++;await dialog.dismiss()})
    await page.route('**/api/**',async route=>{
     const req=route.request(),url=new URL(req.url()),path=url.pathname.replace(/\/$/,'')
     let payload=[]
     if(path.endsWith('/auth/me'))payload=identity
     else if(path.endsWith('/api/session'))payload={authenticated:true}
     else if(path.endsWith('/branches'))payload=[{id:'qa-property',name:'Test Retail Property'}]
     else if(path.endsWith('/retail-catalogue')){
      const q=(url.searchParams.get('q')||'').toLowerCase(),barcode=url.searchParams.get('barcode')
      const list=products.filter(p=>barcode?p.barcodes.includes(barcode):!q||(p.name+' '+p.sku).toLowerCase().includes(q))
      payload={stores:[store],results:url.searchParams.get('store')?list:[],count:list.length,manager:role==='Cost Controller'}
     }else if(path.endsWith('/retail-checkout/tills'))payload={pilot_enabled:true,fictional_demo:false,tills:[till]}
     else if(path.endsWith('/retail-checkout/quote')){
      const body=req.postDataJSON(),lines=body.lines.map(l=>{const p=products.find(p=>p.id===l.offer);return {offer:l.offer,item:p.id,name:p.name,unit:p.unit,quantity:l.quantity,unit_price:p.price.retail_price,gross:(Number(l.quantity)*Number(p.price.retail_price)).toFixed(2),tax:'0'}})
      const gross=lines.reduce((v,l)=>v+Number(l.gross),0).toFixed(2)
      payload={lines,lots:[],gross,net:gross,tax:'0',fingerprint:'qa-fingerprint-'+JSON.stringify(body.lines)}
     }else if(path.endsWith('/retail-checkout/cash')){cashWrites++;await route.fulfill({status:500,body:'Unexpected test cash write'});return}
     else if(path.endsWith('/retail-performance'))payload=report
     else if(path.endsWith('/retail-returns'))payload={enabled:false,inspection_enabled:false,sale:null,lines:[],results:[],truncated:false}
     await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
    })
    await page.goto(base)
    const target=role==='Cashier'?'retail-checkout':'retail-performance'
    await page.locator('.neo-workspace[data-route="'+target+'"]').waitFor()
    await page.locator('.axis-retail-shell').waitFor()
    assert.equal(await page.locator('.neo-app-shell').getAttribute('data-ui-design'),'retail-midnight')
    assert.equal(await page.locator('.neo-sidebar').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(20, 40, 63)')
    assert.equal(await page.locator('.neo-nav-item[data-route="bar-pos"]').count(),0)
    assert.equal(await page.locator('.neo-nav-item[data-route="retail-checkout-preview"]').count(),0)
    async function fits(label){assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),label+' does not fit viewport')}
    async function go(route){if(viewport.label==='mobile')await page.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')));await page.locator('.neo-nav-item[data-route="'+route+'"]').click();await page.locator('.neo-workspace[data-route="'+route+'"]').waitFor()}
    if(role==='Cashier'){
     await page.locator('.rc-product').first().waitFor()
     assert.equal(await page.locator('.rc-product').count(),3)
     assert.ok(await page.getByRole('button',{name:/fresh milk 500 ml/i}).isDisabled(),'Uncontrolled expiry offer must not be selectable')
     await page.locator('.rc-product').filter({hasText:'Rice 1 kg'}).click()
     await page.getByRole('button',{name:'Increase Rice 1 kg'}).click()
     await page.locator('.rp-total strong').filter({hasText:'9,000.00'}).waitFor()
     await page.getByLabel('Cash received (UGX)').fill('10000')
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isEnabled(),'Verified quote and valid tender should enable payment')
     await page.locator('.rc-basket').getByRole('button',{name:/Hold/}).click()
     await page.getByText('Your basket is empty').waitFor()
     await page.locator('.rc-basket').getByRole('button',{name:/Recall/}).click()
     await page.locator('.rp-total strong').filter({hasText:'9,000.00'}).waitFor()
     await page.getByRole('searchbox',{name:'Browse products'}).fill('soap')
     await page.locator('.rc-product').filter({hasText:'Household laundry soap'}).waitFor()
     assert.equal(await page.locator('.rc-product').count(),1)
     await page.getByRole('searchbox',{name:'Browse products'}).fill('')
     await page.locator('.rc-product').filter({hasText:'Rice 1 kg'}).waitFor()
     if(viewport.label==='mobile'){await page.getByRole('button',{name:/View basket/}).click();assert.ok(await page.locator('.rc-basket').isVisible())}
     await page.getByLabel('Cash received (UGX)').fill('10000')
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isEnabled())
     await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0)})
     await fits('checkout')
     await page.screenshot({path:out+'/retail-checkout-'+viewport.label+'.png',fullPage:true,animations:'disabled'})
     // Custom modal shows the exact quoted amounts; cancel/Escape never writes cash.
     await page.getByRole('button',{name:/Confirm cash sale/}).click()
     const payment=page.getByRole('alertdialog',{name:'Confirm cash sale'})
     await payment.waitFor()
     assert.ok(await payment.getByText('UGX 9,000.00',{exact:true}).isVisible())
     assert.ok(await payment.getByText('UGX 10,000.00',{exact:true}).isVisible())
     assert.ok(await payment.getByText('UGX 1,000.00',{exact:true}).isVisible())
     await page.keyboard.press('F12')
     assert.ok(await payment.isVisible())
     await page.screenshot({path:out+'/retail-cash-confirmation-'+viewport.label+'.png',animations:'disabled'})
     await page.keyboard.press('Escape')
     await payment.waitFor({state:'hidden'})
     assert.equal(cashWrites,0)
     await page.getByRole('button',{name:/Confirm cash sale/}).click()
     await payment.getByRole('button',{name:'Cancel',exact:true}).click()
     await payment.waitFor({state:'hidden'})
     assert.ok(await page.getByRole('button',{name:'Remove Rice 1 kg'}).isVisible())
     // A canceled navigation preserves the basket; confirmed navigation resumes once.
     async function requestReturns(){
      if(viewport.label==='mobile')await page.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')))
      await page.locator('.neo-nav-item[data-route="retail-returns"]').click()
     }
     await requestReturns()
     const discard=page.getByRole('alertdialog',{name:'Discard unsaved baskets?'})
     await discard.waitFor();await discard.getByRole('button',{name:'Keep selling'}).click()
     await discard.waitFor({state:'hidden'})
     assert.ok(await page.getByRole('button',{name:'Remove Rice 1 kg'}).isVisible())
     await requestReturns();await discard.getByRole('button',{name:'Discard baskets'}).click()
     await page.locator('.neo-workspace[data-route="retail-returns"]').waitFor()
     await page.getByRole('heading',{name:'Returns & refunds'}).waitFor();await fits('returns')
     await page.screenshot({path:out+'/retail-returns-'+viewport.label+'.png',fullPage:true})
    }else{
     await page.getByText('Current stock value',{exact:true}).waitFor();await fits('sales dashboard')
     await page.screenshot({path:out+'/retail-dashboard-'+viewport.label+'.png',fullPage:true,animations:'disabled'})
     await go('retail-catalogue');await page.locator('.rp-table').getByText('Rice 1 kg',{exact:true}).waitFor();await fits('catalogue')
     if(viewport.label==='mobile')assert.ok(await page.locator('.rp-catalogue-table').evaluate(el=>el.scrollWidth<=el.clientWidth+2),'Mobile product cards must not scroll sideways')
     await page.screenshot({path:out+'/retail-catalogue-'+viewport.label+'.png',fullPage:true})
     await page.locator('.rp-table').getByRole('button',{name:'Revise price'}).first().click()
     assert.ok(await page.getByRole('heading',{name:'Schedule price revision'}).isVisible())
     await page.locator('.rp-catalogue-table').evaluate(el=>el.scrollLeft=0)
     await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0)})
     await page.screenshot({path:out+'/retail-price-editor-'+viewport.label+'.png',fullPage:true})
    }
    assert.equal(cashWrites,0,'Visual smoke must not post cash receipts')
    assert.equal(browserDialogs,0,'Retail actions must not invoke browser prompts')
   }finally{await context.close()}
  }
 }
 // Real combined workspace component; synthetic API exchange only.
 for(const viewport of [{width:1440,height:900,label:'desktop'},{width:390,height:844,label:'mobile'}]){
  const context=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
  try{
   const common={name:'Named QA Manager',role:'Cost Controller',is_staff:false,is_superuser:false,deployment_profile:'combined',permissions:['inventory.view_item','inventory.view_category']}
   const hotel={...common,id:'qa-hotel-manager',username:'qa-hotel',branch_id:'qa-hotel',branch_name:'QA Hotel',industry_modules:['core','hospitality']}
   const retail={...common,id:'qa-retail-manager',username:'qa-retail',branch_id:'qa-market',branch_name:'QA Market',industry_modules:modules}
   let identity=hotel, token='a'.repeat(40), switched=0
   await context.addInitScript(({hotel})=>{
    if(!localStorage.getItem('hms_token')){
     localStorage.setItem('hms_user',JSON.stringify(hotel))
     localStorage.setItem('hms_token','a'.repeat(40))
     localStorage.setItem('hms_last_activity',String(Date.now()))
    }
   },{hotel})
   const page=await context.newPage()
   await page.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname.replace(/\/$/,'')
    let result=[]
    if(path.endsWith('/api/session')) result={authenticated:true}
    else if(path.endsWith('/auth/me')) result=identity
    else if(path.endsWith('/auth/workspaces')){
     if(req.method()==='POST'){
      assert.equal(req.headers().authorization,'Token '+token)
      const sector=req.postDataJSON().sector
      identity=sector==='retail'?retail:hotel
      token=(sector==='retail'?'b':'c').repeat(40);switched++
      result={token,user:identity}
     }else result={workspaces:[
      {sector:'hospitality',branch_id:hotel.branch_id,branch_name:hotel.branch_name,active:identity===hotel},
      {sector:'retail',branch_id:retail.branch_id,branch_name:retail.branch_name,active:identity===retail},
     ]}
    }else if(path.endsWith('/branches'))result=[{id:identity.branch_id,name:identity.branch_name}]
    else if(path.endsWith('/retail-performance'))result=report
    assert.ok(!path.endsWith('/retail-checkout/cash'),'No cash write during switch')
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(result)})
   })
   await page.goto(base)
   const picker=page.getByRole('button',{name:'Operating workspace'})
   await picker.waitFor()
   await page.waitForFunction(()=>!document.querySelector('[aria-label="Operating workspace"]')?.disabled)
   await picker.click()
   await page.getByRole('option',{name:'Supermarket · QA Market'}).waitFor()
   await page.screenshot({path:out+'/combined-workspace-selector-'+viewport.label+'.png',fullPage:true})
   await page.getByRole('option',{name:'Supermarket · QA Market'}).click()
   await page.locator('.neo-workspace[data-route="retail-performance"]').waitFor()
   assert.equal(switched,1)
   assert.equal(await page.evaluate(()=>localStorage.getItem('hms_token')),'b'.repeat(40))
   assert.ok((await picker.innerText()).includes('Supermarket'))
   await page.waitForFunction(()=>!document.querySelector('[aria-label="Operating workspace"]')?.disabled)
   await picker.click()
   await page.getByRole('option',{name:'Hotel · QA Hotel'}).click()
   await page.waitForFunction(()=>document.querySelector('[aria-label="Operating workspace"]')?.textContent?.includes('Hotel'))
   assert.equal(switched,2)
   assert.equal(await page.evaluate(()=>localStorage.getItem('hms_token')),'c'.repeat(40))
   assert.equal(await page.locator('.application-root.axis-retail-shell').count(),0)
  }finally{await context.close()}
 }
 console.log('Combined hotel / supermarket manager switch verified in desktop and mobile layouts.')
 console.log('Retail: authenticated cashier, management, catalogue editor, expiry protection, quote, hold/recall and mobile layout checks passed.')
}finally{await browser.close()}

