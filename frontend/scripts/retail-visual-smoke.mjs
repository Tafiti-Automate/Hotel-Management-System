// Test real authenticated screens against synthetic API responses only.
// No client logins, live database, cash receipt, or stock mutation is performed.
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const base='http://127.0.0.1:3000',out='visual-artifacts'
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,...(process.env.AXIS_TEST_CHROMIUM?{executablePath:process.env.AXIS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}:{})})
const roles=['Cashier','Cost Controller']
const modules=['core','retail_catalogue','retail_checkout','retail_returns','retail_analytics','retail_devices']
const store={id:'qa-outlet',name:'North Market'}
const date=new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
const products=[
 {id:'rice',name:'Rice 1 kg',sku:'000001',brand:'',photo_thumbnail:"data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHBYWICwgIyYnKSopGR8tMC0oMCUoKSj/2wBDAQcHBwoIChMKChMoGhYaKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCj/wAARCABAAEADASIAAhEBAxEB/8QAGwAAAgMBAQEAAAAAAAAAAAAABQYCAwQBAAj/xAA3EAACAQIDBgMECAcAAAAAAAABAhEAAwQSIQUGMUFRcRMyYRQikcEHIzOBodHw8RUlNDVSU7H/xAAZAQADAQEBAAAAAAAAAAAAAAAAAQQCAwX/xAAcEQACAgMBAQAAAAAAAAAAAAAAAQIRAxMyMRL/2gAMAwEAAhEDEQA/APqioXLi2wC5ianWDaxCWVuMYVTBPSaPANBxVkcW/A1z2yx/n+BoRcuG2BpIYSCDIqhsXCER6zWHkijSgw+2LsL5nj7jUfbsP/sHwNAPaWAnLMjrVftJYgBRJHHpS2xH8MZUxdh3Cq8sdBoavpe2M64jGlQv2PvOeQPIUw1tO1aMtUerDtwhdl4gsJAA/wC1uodvAf5Te1A4ce9KXjCPot2sQwtZS31R1CjiO1SW4hk8I4ZjzrCr5RBnNznn26VYbgCS0gHUrxNQWV0Wu0SSwABgRWa9isv2bZQ/l+dduXGZnzsIHGst11yEqxIYFVPrSsdDJuQPq8YZBGZQIEdaZqWtx/6XFkkk5wNe1MtXYuESz6Z6hO8/9qb3o98a0WoJva0bPtqToz9J5VqfLFD1CorhQwKIWX3o5/vXmZnMaKR5tNSK5qVKEDMNczc/SoywnygmdSeIrzixHGINsHVQNU1EnvVbN4au0EGQIaNPTvXRle4WQtnnuB2/OoEgkOysARBUyZPDWkA1bj6YfFrGgcH4g0zUr7jsCuNAPNfnTRXoYuEST6Z6gW9RZrFlFEwS7HmB1o4eGlA9q7FxOOYlcc1sEzGWfnTmm4tIUHTtijduoq+GGaWnQj9fo1lN5CS0gA80PTr6Uav7j4285Y7aInkLA/Osp+jvFZY/jlwdsOoqXRI77Yg0YlLyhvNbH3fGrFvBlzKC2YaENExWw/RziywJ29e05eAkVdb3AxaMCdtXDHLwFFGiQbYhTclwMRi0Z5doIB0On7020s7H3bv7Pvi8cebjjmbYHzplWY141VjTjGmcJtN2j//Z",unit:'Bag',factor:'1',weighted:false,barcodes:['000001'],stock_base:'25',available_packs:'25',active:true,conversion_ok:true,requires_fefo:false,fefo_enabled:false,price:{id:'price1',retail_price:'4500.00',effective_date:date,wholesale_price:null,wholesale_minimum:null,tax_category:'standard',tax_rate:'0'},estimated_pack_cost:'2800'},
 {id:'milk',name:'Fresh milk 500 ml',sku:'000002',brand:'',unit:'Pack',factor:'1',weighted:false,barcodes:['000002'],stock_base:'10',available_packs:'10',active:true,conversion_ok:true,requires_fefo:true,fefo_enabled:false,price:{id:'price2',retail_price:'2500.00',effective_date:date,wholesale_price:null,wholesale_minimum:null,tax_category:'standard',tax_rate:'0'},estimated_pack_cost:'1500'},
 {id:'soap',name:'Household laundry soap 1 kg',sku:'000003',brand:'',unit:'Piece',factor:'1',weighted:false,barcodes:['000003'],stock_base:'8',available_packs:'8',active:true,conversion_ok:true,requires_fefo:false,fefo_enabled:false,price:{id:'price3',retail_price:'8000.00',effective_date:date,wholesale_price:null,wholesale_minimum:null,tax_category:'standard',tax_rate:'0'},estimated_pack_cost:'5500'},
 {id:'chocolate',name:'Chocolate bar 45g',sku:'SMK-H-0039',brand:'',unit:'Piece',factor:'1',weighted:false,barcodes:['000004'],stock_base:'9',available_packs:'9',active:true,conversion_ok:true,requires_fefo:false,fefo_enabled:false,price:{id:'price4',retail_price:'3500.00',effective_date:date,wholesale_price:null,wholesale_minimum:null,tax_category:'standard',tax_rate:'0'},estimated_pack_cost:'2000'},
]
const till={id:'qa-till',store:store.id,status:'open',business_date:date,opening_float:'50000',registered_cash_sales:'0',expected_cash:'50000',closing_count:null,variance:null}
const report={stores:[store],start:date,end:date,transactions:12,gross:'220000',refunds:'10000',net_revenue:'210000',net_tax:'0',cogs:'145000',gross_profit:'65000',gross_margin:'30.95',average_basket:'17500',days:[{date,gross:'220000',refunds:'10000',transactions:12}],posting:[],stock_value:'5500000',unvalued_balances:0,expired_lots:1,near_expiry_lots:2,expiry_rows:[{item:'Milk 500 ml',store:store.name,batch:'M1',expiry:date,remaining:'2'}],notice:'Synthetic operational records for UI tests',cashiers:[{id:'qa-cashier',name:'Synthetic cashier',transactions:12,gross:'220000',refunds:'10000',net_cash:'210000'}],outlets:[{...store,transactions:12,gross:'220000',refunds:'10000',net_cash:'210000'}],products:[{id:'rice',sku:'000001',name:'Rice 1 kg',gross:'45000',base_quantity:'10'}],categories:[{name:'Groceries',gross:'45000'}],product_notice:'Gross sales before returns'}
try {
 for(const role of roles){
  for(const viewport of [{width:1440,height:900,label:'desktop',mode:'light'},{width:390,height:844,label:'mobile',mode:'light'},{width:1440,height:900,label:'desktop-dark',mode:'dark'}]){
   const context=await browser.newContext({viewport:{width:viewport.width,height:viewport.height},reducedMotion:'reduce'})
   try{
    const identity={id:'qa-retail-'+role,username:'qa-retail',name:'Retail QA',role,branch_id:'qa-property',branch_name:'Test Retail Property',is_staff:true,is_superuser:false,deployment_profile:'retail_preview',industry_modules:modules,permissions:['inventory.view_item','inventory.view_category']}
    await context.addInitScript(({identity,mode})=>{
     localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()));localStorage.setItem('hms_appearance',JSON.stringify({mode,accentName:'Emerald',density:'Airy'}))
    },{identity,mode:viewport.mode})
    const page=await context.newPage();let cashWrites=0,browserDialogs=0,failNextQuote=false,returnWrites=0,priceWrites=0,barcodeWrites=0,inspectionWrites=0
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
     }else if(path.endsWith('/retail-catalogue/labels/preview')){
      const body=req.postDataJSON();assert.equal(role,'Cost Controller');assert.equal(body.store,store.id)
      payload={store:store.name,width_mm:50,height_mm:30,total:body.labels.reduce((n,r)=>n+r.quantity,0),labels:body.labels.map(r=>{const p=products.find(p=>p.id===r.offer);return {...r,name:p.name,sku:p.sku,unit:p.unit,price:null,modules:88,width_mm:33.528,bars:[{x:10,width:2},{x:13,width:1},{x:16,width:1},{x:76,width:2}]}})}
     }else if(path.endsWith('/retail-checkout/tills'))payload={pilot_enabled:true,fictional_demo:false,tills:[till]}
     else if(path.endsWith('/retail-checkout/quote')){
      if(failNextQuote){failNextQuote=false;await route.abort('internetdisconnected');return}
      const body=req.postDataJSON(),lines=body.lines.map(l=>{const p=products.find(p=>p.id===l.offer);return {offer:l.offer,item:p.id,name:p.name,unit:p.unit,quantity:l.quantity,unit_price:p.price.retail_price,gross:(Number(l.quantity)*Number(p.price.retail_price)).toFixed(2),tax:'0'}})
      const gross=lines.reduce((v,l)=>v+Number(l.gross),0).toFixed(2)
      // Exercise the physical lot gate without any live stock or receipt write.
      const soap=lines.find(l=>l.offer==='soap'),lots=soap?[{item:'soap',batch_id:'soap-batch',batch_number:'LOT-001',expiry_date:'2027-02-01',quantity:soap.quantity}]:[]
      payload={lines,lots,gross,net:gross,tax:'0',fingerprint:'qa-fingerprint-'+JSON.stringify(body.lines)}
     }else if(path.endsWith('/retail-checkout/cash')){cashWrites++;await route.fulfill({status:500,body:'Unexpected test cash write'});return}
     else if(path.endsWith('/retail-performance'))payload=report
     else if(path.endsWith('/retail-till-control'))payload={outlets:[],tills:[],recent_closed:[],can_configure:role==='General Manager',can_review:role==='General Manager'||role==='Financial Manager'}
     else if(path.endsWith('/retail-catalogue/rice/prices')&&req.method()==='POST'){
      priceWrites++;assert.equal(role,'Cost Controller');assert.equal(req.postDataJSON().retail_price,'4600');assert.equal(req.postDataJSON().evidence,'Synthetic verified new selling price')
      await route.fulfill({status:201,contentType:'application/json',body:JSON.stringify({id:'qa-price'})});return
     }else if(path.endsWith('/retail-catalogue/rice/barcodes')&&req.method()==='POST'){
      barcodeWrites++;assert.equal(role,'Cost Controller');assert.deepEqual(req.postDataJSON().barcodes,['000099'])
      await route.fulfill({status:201,contentType:'application/json',body:JSON.stringify({id:'qa-barcode'})});return
     }else if(path.endsWith('/retail-returns')&&req.method()==='POST'){
      returnWrites++;assert.equal(role,'Cashier');const body=req.postDataJSON();assert.equal(body.sale,'qa-sale');assert.equal(body.offer,'rice');assert.equal(body.quantity,'1');assert.equal(body.disposition,'damaged');assert.ok(body.request_key)
      await route.fulfill({status:201,contentType:'application/json',body:JSON.stringify({id:'qa-return'})});return
     }else if(path.endsWith('/inspection')&&req.method()==='POST'){
      inspectionWrites++;await route.fulfill({status:500,body:'Unexpected inspection write'});return
     }else if(path.endsWith('/retail-returns')){
      const receipt=url.searchParams.get('receipt'),line={offer:'rice',name:'Rice 1 kg',quantity:'2',remaining:'2',gross:'9000.00'}
      const row={id:'qa-return',receipt:'RET-QA-1',name:'Rice 1 kg',quantity:'1',gross:'4500.00',tax:'0.00',status:'pending',disposition:'damaged',reason:'Synthetic damaged package return',review_note:'',payout_note:'',inspection:null,stock_restored:false,journal_status:'pending'}
      payload={enabled:true,inspection_enabled:true,sale:receipt==='RET-QA-1'?'qa-sale':null,lines:receipt==='RET-QA-1'?[line]:[],results:role==='Cashier'?(returnWrites?[row]:[]):[{...row,id:'qa-inspection',receipt:'RET-QA-INS',status:'paid',disposition:'received'}],truncated:false}
     }
     await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
    })
    await page.goto(base)
    const target=role==='Cashier'?'retail-checkout':'retail-performance'
    await page.locator('.neo-workspace[data-route="'+target+'"]').waitFor()
    await page.locator('.axis-retail-shell').waitFor()
    assert.equal(await page.locator('.neo-app-shell').getAttribute('data-ui-design'),'retail-evergreen')
    assert.equal(await page.locator('.neo-sidebar').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(54, 81, 75)')
    assert.equal(await page.locator('.application-root').evaluate(el=>getComputedStyle(el).getPropertyValue('--bg').trim().toLowerCase()),viewport.mode==='dark'?'#172626':'#eaf1f1')
    assert.equal(await page.locator('.neo-sidebar .neo-nav-item.is-active').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(234, 241, 241)')
    assert.equal(await page.locator('.neo-nav-item[data-route="bar-pos"]').count(),0)
    assert.equal(await page.locator('.neo-nav-item[data-route="retail-checkout-preview"]').count(),0)
    async function fits(label){assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),label+' does not fit viewport')}
    async function go(route){if(viewport.label==='mobile')await page.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')));await page.locator('.neo-nav-item[data-route="'+route+'"]').click();await page.locator('.neo-workspace[data-route="'+route+'"]').waitFor()}
    if(role==='Cashier'){
     await page.getByRole('heading',{name:'POS',exact:true}).waitFor()
     assert.equal(await page.locator('.neo-nav-item[data-route="retail-barcodes"]').count(),0)
     await page.locator('.rc-product').first().waitFor()
     assert.equal(await page.locator('.rc-product').count(),4)
     await page.getByRole('button',{name:'Product list',exact:true}).click()
     assert.equal(await page.locator('.rc-product-list .rc-product').count(),4)
     await fits('compact product list')
     await page.getByRole('button',{name:'Product grid',exact:true}).click()
     await page.getByRole('button',{name:'Receipt history',exact:true}).click()
     const history=page.getByRole('dialog',{name:'Receipt history & reconciliation'})
     assert.ok(await history.evaluate(el=>el.matches(':modal')))
     await history.getByRole('button',{name:'Close',exact:true}).click()
     await page.getByRole('button',{name:'Close till',exact:true}).click()
     const tillDialog=page.getByRole('dialog',{name:'Count and close till'})
     assert.equal(await tillDialog.getByLabel('Physical closing count').inputValue(),'')
     assert.ok(await tillDialog.getByRole('button',{name:'Review closing count'}).isDisabled())
     await tillDialog.getByRole('button',{name:'Cancel',exact:true}).click()
     const uploaded=page.locator('.rc-product [data-photo-source="uploaded"] img')
     await uploaded.waitFor();assert.ok(await uploaded.evaluate(async img=>{await img.decode();return img.naturalWidth>0}))
     const reference=page.locator('.rc-product [data-photo-source="reference"] .retail-product-reference')
     await reference.waitFor();assert.ok(await reference.evaluate(async el=>{
      const url=getComputedStyle(el).backgroundImage.slice(5,-2);const img=new Image();img.src=url
      await img.decode();return img.naturalWidth>0
     }))
     if(viewport.label==='desktop'){
      const main=page.locator('.neo-app-main'),sidebar=page.locator('.neo-sidebar')
      const before=await main.boundingBox()
      await page.getByRole('button',{name:'Collapse navigation'}).click()
      await page.waitForFunction(()=>{const a=document.querySelector('.neo-sidebar').getBoundingClientRect(),b=document.querySelector('.neo-app-main').getBoundingClientRect();return a.width<90&&Math.abs(a.right-b.left)<=2})
      const after=await main.boundingBox(),rail=await sidebar.boundingBox(),toggle=await page.getByRole('button',{name:'Expand navigation'}).boundingBox()
      assert.ok(after.width-before.width>100,'Collapsed navigation must reclaim workspace width')
      assert.ok(toggle.x+toggle.width<=rail.x+rail.width+1,'Expand control must stay within the rail')
      await fits('collapsed checkout')
      await page.screenshot({path:out+'/retail-checkout-collapsed.png',fullPage:true,animations:'disabled'})
      await page.setViewportSize({width:980,height:900})
      await page.waitForFunction(()=>Math.abs(document.querySelector('.neo-app-main').getBoundingClientRect().left)<=2)
      await fits('tablet checkout')
      await page.setViewportSize({width:1440,height:900})
      await page.getByRole('button',{name:'Expand navigation'}).click()
      await page.waitForFunction(()=>{const a=document.querySelector('.neo-sidebar').getBoundingClientRect(),b=document.querySelector('.neo-app-main').getBoundingClientRect();return a.width>200&&Math.abs(a.right-b.left)<=2})
     }
     assert.ok(await page.getByRole('button',{name:/fresh milk 500 ml/i}).isDisabled(),'Uncontrolled expiry offer must not be selectable')
     failNextQuote=true
     await page.locator('.rc-product').filter({hasText:'Rice 1 kg'}).click()
     await page.locator('.rc-quote-status, .rc-error').filter({hasText:'Connection interrupted'}).waitFor()
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isDisabled())
     await page.getByRole('button',{name:'Refresh',exact:true}).click()
     // Refresh must recover a quote for the unchanged basket after a lost connection.
     await page.locator('.rp-total strong').filter({hasText:'4,500.00'}).waitFor()
     await page.getByRole('button',{name:'Increase Rice 1 kg'}).click()
     await page.locator('.rp-total strong').filter({hasText:'9,000.00'}).waitFor()
     const basket=page.locator('.rc-basket')
     await basket.locator('.rc-basket-photo [data-photo-source="uploaded"] img').waitFor()
     assert.equal(await basket.locator('.rc-basket-line').count(),1)
     assert.ok(await page.getByRole('button',{name:'Card',exact:true}).isDisabled())
     assert.ok(await page.getByRole('button',{name:'Mobile Money',exact:true}).isDisabled())
     assert.ok(await page.getByRole('button',{name:'Split',exact:true}).isDisabled())
     assert.equal(await page.locator('.rc-basket-lines').evaluate(el=>getComputedStyle(el).overflowY),'auto')
     // Underpayment must show an outstanding balance and never enable charge.
     await page.keyboard.press('F8')
     assert.ok(await page.getByLabel('Cash received (UGX)').evaluate(el=>document.activeElement===el))
     await page.getByLabel('Cash received (UGX)').fill('8000')
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isDisabled())
     assert.ok(await page.locator('.rc-change').getByText('Balance due (UGX)',{exact:true}).isVisible())
     assert.ok(await page.locator('.rc-change').getByText('1,000.00',{exact:true}).isVisible())
     await page.getByLabel('Cash received (UGX)').fill('10000')
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isEnabled(),'Verified quote and valid tender should enable payment')
     assert.ok(await page.locator('.rc-pay-button').getByText('Charge UGX 9,000.00',{exact:true}).isVisible())
     assert.equal(await page.locator('.rc-pay-button').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(54, 81, 75)','Checkout primary action uses forest green')
     assert.equal(await page.locator('.rp-total').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(43, 68, 62)','Checkout total uses deep green')
     const paymentOffset=await page.locator('.rc-checkout-side').evaluate(el=>el.querySelector('.rc-payment').getBoundingClientRect().top-el.getBoundingClientRect().top)
     // A new lot allocation requires explicit confirmation even when the details are collapsed.
     await page.locator('.rc-product').filter({hasText:'Household laundry soap'}).click()
     await page.locator('.rp-total strong').filter({hasText:'17,000.00'}).waitFor()
     await page.getByLabel('Cash received (UGX)').fill('30000')
     const lots=page.locator('.rc-lot-check')
     await lots.waitFor()
     await page.getByText('Checking server prices and available stock…',{exact:true}).waitFor({state:'hidden'})
     if(viewport.label==='desktop'){
      const nextOffset=await page.locator('.rc-checkout-side').evaluate(el=>el.querySelector('.rc-payment').getBoundingClientRect().top-el.getBoundingClientRect().top)
      assert.ok(Math.abs(nextOffset-paymentOffset)<=3,'Payment summary should stay anchored as basket rows increase')
     }
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isDisabled())
     await lots.locator('summary').click()
     await lots.getByLabel('Physical goods match all allocated lots.').check()
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isEnabled())
     await lots.locator('summary').click()
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isEnabled())
     await basket.getByRole('button',{name:'Increase Household laundry soap 1 kg'}).click()
     await page.locator('.rp-total strong').filter({hasText:'25,000.00'}).waitFor()
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isDisabled(),'Changed allocation requires a new physical lot check')
     await basket.getByRole('button',{name:'Remove Household laundry soap 1 kg'}).click()
     await page.locator('.rp-total strong').filter({hasText:'9,000.00'}).waitFor()
     await page.getByLabel('Cash received (UGX)').fill('10000')
     assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isEnabled())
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
     assert.equal(await payment.getByRole('button',{name:'Record sale',exact:true}).evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(54, 81, 75)','Cash confirmation uses the same evergreen primary action')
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
     await page.getByLabel('Original receipt number').fill('RET-QA-1')
     await page.getByRole('button',{name:'Find receipt',exact:true}).click()
     await page.getByRole('button',{name:'Request partial return',exact:true}).click()
     let request=page.getByRole('dialog',{name:'Request partial return'})
     assert.ok(await request.evaluate(el=>el.matches(':modal')))
     await request.getByLabel('Original line').selectOption('rice')
     await request.getByLabel('Reason and evidence').fill('Synthetic damaged package return')
     assert.ok(await request.getByRole('button',{name:'Request approval'}).isEnabled())
     await request.getByRole('button',{name:'Cancel',exact:true}).click()
     assert.equal(returnWrites,0,'Cancellation must not request a refund')
     await page.getByRole('button',{name:'Request partial return',exact:true}).click()
     await request.getByLabel('Original line').selectOption('rice')
     await request.getByLabel('Reason and evidence').fill('Synthetic damaged package return')
     await request.getByRole('button',{name:'Request approval'}).click()
     await request.waitFor({state:'hidden'})
     await page.getByRole('button',{name:/^Pending review/}).click()
     await page.getByRole('button',{name:'Open return'}).click()
     const details=page.getByRole('dialog',{name:'Return details'})
     await details.getByText('Synthetic damaged package return',{exact:true}).waitFor()
     assert.equal(await details.getByRole('button',{name:'Record confirmed cash payout'}).count(),0)
     assert.equal(returnWrites,1)
     await details.getByRole('button',{name:'Close',exact:true}).click()
     await page.screenshot({path:out+'/retail-returns-'+viewport.label+'.png',fullPage:true})
    }else{
     await page.getByText('Current stock value',{exact:true}).waitFor();await fits('sales dashboard')
     await page.screenshot({path:out+'/retail-dashboard-'+viewport.label+'.png',fullPage:true,animations:'disabled'})
     await go('retail-catalogue');await page.locator('.rp-table').getByText('Rice 1 kg',{exact:true}).waitFor();await fits('catalogue')
     if(viewport.label==='mobile')assert.ok(await page.locator('.rp-catalogue-table').evaluate(el=>el.scrollWidth<=el.clientWidth+2),'Mobile product cards must not scroll sideways')
     await page.screenshot({path:out+'/retail-catalogue-'+viewport.label+'.png',fullPage:true})
     await page.locator('.rp-table').getByRole('button',{name:'Add photo'}).first().click()
     await page.getByLabel('Product photo (JPEG, PNG or WebP)').waitFor()
     const photo=page.getByRole('dialog',{name:'Product photography'})
     assert.ok(await photo.evaluate(el=>el.matches(':modal')))
     await photo.getByRole('button',{name:'Cancel',exact:true}).click()
     await page.locator('.rp-table').getByRole('button',{name:'Revise price'}).first().click()
     const priceDialog=page.getByRole('dialog',{name:'Schedule price revision'})
     await priceDialog.waitFor();assert.ok(await priceDialog.evaluate(el=>el.matches(':modal')))
     await priceDialog.getByLabel('Retail price, tax inclusive (UGX)',{exact:true}).fill('4600')
     await priceDialog.getByLabel('Price and tax policy evidence').fill('Synthetic verified new selling price')
     await page.screenshot({path:out+'/retail-price-editor-'+viewport.label+'.png'})
     await priceDialog.getByRole('button',{name:'Record price revision',exact:true}).click()
     await priceDialog.waitFor({state:'hidden'});assert.equal(priceWrites,1)
     await page.locator('.rp-table').getByRole('button',{name:'Add barcodes'}).first().click()
     const barcodeDialog=page.getByRole('dialog',{name:'Register package barcodes'})
     await barcodeDialog.getByLabel('Scan or enter barcode(s) from the package').fill('000099')
     await barcodeDialog.getByRole('button',{name:'Register barcodes',exact:true}).click()
     await barcodeDialog.waitFor({state:'hidden'});assert.equal(barcodeWrites,1)
     await page.getByRole('button',{name:'Import products',exact:true}).click()
     await page.getByRole('dialog',{name:'Bulk product import'}).getByRole('button',{name:'Close',exact:true}).click()
     await go('retail-barcodes')
     await page.getByRole('heading',{name:'Barcode & label management'}).waitFor()
     const riceRow=page.locator('.bl-table tbody tr').filter({hasText:'Rice 1 kg'})
     await riceRow.getByRole('button',{name:'Register',exact:true}).click()
     await page.getByRole('dialog',{name:'Register package barcode'}).getByRole('button',{name:'Cancel',exact:true}).click()
     await riceRow.getByRole('button',{name:'Add label',exact:true}).click()
     await page.getByLabel('Copies for 000001').fill('3')
     await page.getByRole('button',{name:'Preview labels'}).click()
     await page.getByRole('button',{name:'Print 3 labels'}).waitFor()
     assert.equal(await page.getByRole('img',{name:'Barcode 000001'}).count(),1)
     await fits('barcode label centre')
     await page.screenshot({path:out+'/retail-barcode-centre-'+viewport.label+'.png',fullPage:true})
     await go('retail-returns')
     await page.getByRole('button',{name:'Open return'}).click()
     const detail=page.getByRole('dialog',{name:'Return details'})
     await detail.getByRole('button',{name:'Record inspection'}).click()
     const inspection=page.getByRole('dialog',{name:'Record goods inspection'})
     await inspection.waitFor();assert.ok(await inspection.evaluate(el=>el.matches(':modal')))
     await inspection.getByRole('button',{name:'Cancel',exact:true}).click()
     await inspection.waitFor({state:'hidden'})
     assert.ok(await detail.isVisible())
     await detail.getByRole('button',{name:'Close',exact:true}).click()
     assert.equal(inspectionWrites,0)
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
    else if(path.endsWith('/retail-till-control'))result={outlets:[],tills:[],recent_closed:[],can_configure:false,can_review:false}
    assert.ok(!path.endsWith('/retail-checkout/cash'),'No cash write during switch')
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(result)})
   })
   await page.goto(base)
   const picker=page.getByRole('button',{name:'Operating workspace'})
   await picker.waitFor()
   await page.waitForFunction(()=>!document.querySelector('[aria-label="Operating workspace"]')?.disabled)
   const hotelSidebarColor=await page.locator('.neo-sidebar').evaluate(el=>getComputedStyle(el).backgroundColor)
   await picker.click()
   await page.getByRole('option',{name:'Supermarket · QA Market'}).waitFor()
   await page.screenshot({path:out+'/combined-workspace-selector-'+viewport.label+'.png',fullPage:true})
   await page.getByRole('option',{name:'Supermarket · QA Market'}).click()
   await page.locator('.neo-workspace[data-route="retail-performance"]').waitFor()
   assert.equal(switched,1)
   assert.equal(await page.locator('.neo-sidebar').evaluate(el=>getComputedStyle(el).backgroundColor),hotelSidebarColor,'Hotel and supermarket have the same sidebar palette')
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

 // A synthetic receipt can be committed while its HTTP response is lost. The
 // mobile cashier must resolve the browser's saved exact request, not take
 // money a second time. UUIDs and the quote fingerprint match the real schema.
 {
  const context=await browser.newContext({viewport:{width:390,height:844}})
  try{
   const identity={id:'qa-cashier-recovery',username:'qa-cashier',name:'Recovery QA',role:'Cashier',branch_id:'qa-property',branch_name:'Test Retail Property',is_staff:true,is_superuser:false,deployment_profile:'retail_preview',industry_modules:modules,permissions:['inventory.view_item','inventory.view_category']}
   await context.addInitScript(identity=>{
    localStorage.setItem('hms_user',JSON.stringify(identity));localStorage.setItem('hms_token','q'.repeat(40));localStorage.setItem('hms_last_activity',String(Date.now()))
   },identity)
   const page=await context.newPage()
   const realStore={id:'10000000-0000-4000-8000-000000000001',name:'Recovery outlet'}
   const realTill={...till,id:'10000000-0000-4000-8000-000000000002',store:realStore.id}
   const realProduct={...products[0],id:'10000000-0000-4000-8000-000000000003'}
   const quote={lines:[{offer:realProduct.id,item:realProduct.id,name:realProduct.name,unit:realProduct.unit,quantity:'1',unit_price:'4500.00',gross:'4500.00',tax:'0'}],lots:[],gross:'4500.00',net:'4500.00',tax:'0',fingerprint:'a'.repeat(64)}
   let requestBody=null,receipt=null,writes=0,lookups=0
   await page.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname.replace(/\/$/,'')
    let payload=[]
    if(path.endsWith('/auth/me'))payload=identity
    else if(path.endsWith('/api/session'))payload={authenticated:true}
    else if(path.endsWith('/branches'))payload=[{id:'qa-property',name:'Test Retail Property'}]
    else if(path.endsWith('/retail-catalogue'))payload={stores:[realStore],results:url.searchParams.get('store')?[realProduct]:[],count:1}
    else if(path.endsWith('/retail-checkout/tills'))payload={pilot_enabled:true,fictional_demo:false,tills:[realTill]}
    else if(path.endsWith('/retail-checkout/quote'))payload=quote
    else if(path.endsWith('/retail-checkout/cash')){
     writes++
     const body=req.postDataJSON()
     if(writes===1){
      requestBody=body
      receipt={...quote,id:'receipt-1',request_key:body.request_key,receipt_number:'SYNTHETIC-001',business_date:date,tendered:'5000',change:'500',journal_status:'posted',notice:'Synthetic only'}
      await route.abort('internetdisconnected');return
     }
     assert.deepEqual(body,requestBody,'A retry must be byte-equivalent to the original recorded request.')
     payload=receipt
    }else if(path.includes('/receipts/')){lookups++;assert.ok(receipt);assert.ok(path.endsWith(requestBody.request_key));payload=receipt}
    else if(path.endsWith('/receipts'))payload={results:receipt?[receipt]:[],count:receipt?1:0}
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(payload)})
   })
   await page.goto(base)
   await page.locator('.rc-product').first().click()
   await page.locator('.rp-total strong').filter({hasText:'4,500.00'}).waitFor()
   await page.getByRole('button',{name:/View basket/}).click()
   await page.getByLabel('Cash received (UGX)').fill('5000')
   await page.getByRole('button',{name:/Confirm cash sale/}).click()
   const payment=page.getByRole('alertdialog',{name:'Confirm cash sale'})
   await payment.waitFor()
   await payment.getByRole('button',{name:'Record sale',exact:true}).evaluate(button=>{button.click();button.click()})
   await page.getByRole('heading',{name:'Payment status unresolved'}).waitFor()
   await page.getByText('Connection interrupted.',{exact:false}).waitFor()
   assert.equal(writes,1,'Double-click must send just one cash request.')
   const stored=await page.evaluate(()=>JSON.parse(localStorage.getItem('axis-retail-pending-v1:qa-cashier-recovery')||'null'))
   assert.deepEqual(stored.payload,requestBody)
   assert.ok(await page.getByRole('button',{name:/Confirm cash sale/}).isDisabled())
   // The workspace's deep URL performs server-side cookie/DRF authorization.
   // Playwright intercepts browser requests only; this fixture deliberately
   // has no real server token. Load a fresh root document in the same browser
   // context and let the authenticated cashier landing route remount the POS.
   // This exercises persisted browser recovery without bypassing a server guard.
   const restarted=await page.goto(base)
   assert.ok(restarted?.ok(),'Synthetic cashier root document must reload successfully.')
   await page.locator('.neo-workspace[data-route="retail-checkout"]').waitFor()
   const recovered=await page.evaluate(()=>JSON.parse(localStorage.getItem('axis-retail-pending-v1:qa-cashier-recovery')||'null'))
   assert.deepEqual(recovered.payload,requestBody,'A fresh document must retain the exact unresolved payment.')
   await page.getByRole('heading',{name:'Payment status unresolved'}).waitFor()
   await page.getByRole('button',{name:'Recover receipt',exact:true}).click()
   await page.locator('.rc-receipt').getByText('SYNTHETIC-001',{exact:true}).waitFor()
   assert.equal(lookups,1);assert.equal(writes,1)
   assert.equal(await page.evaluate(()=>localStorage.getItem('axis-retail-pending-v1:qa-cashier-recovery')),null)
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Recovered mobile POS must fit viewport.')
  }finally{await context.close()}
 }
 console.log('Retail mobile lost-response and double-click receipt recovery passed.')

 console.log('Combined hotel / supermarket manager switch verified in desktop and mobile layouts.')
 console.log('Retail: authenticated cashier, management, catalogue editor, expiry protection, quote, hold/recall and mobile layout checks passed.')
}finally{await browser.close()}

