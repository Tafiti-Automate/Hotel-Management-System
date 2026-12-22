import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {PRODUCT_NAME,PRODUCT_DESCRIPTION,productBrand,browserProductBrand} from '../../lib/productBrand.ts'
import {resolveProductBrand} from '../../lib/productBrandRouting.ts'
import {tenantRoute} from '../../lib/tenantRouting.ts'
import {GET as requestBrand} from '../../../app/product-brand/route.ts'
const src=(path)=>readFileSync(new URL(path,import.meta.url),'utf8')
const base={tenantId:'12345678-1234-1234-1234-123456789abc',backend:'http://axis-tenant-hotel:8000',profile:'hospitality'}
const raw=JSON.stringify({'hotel.example.test':base,'i3.example.test':{...base,tenantId:'12345678-1234-1234-1234-123456789abd',backend:'http://axis-tenant-i3:8000',profile:'combined',brand:'i3'}})
test('Tafiti AXIS remains the default and I3 is a separate approved identity',()=>{
 assert.equal(PRODUCT_NAME,'Tafiti AXIS')
 assert.equal(PRODUCT_DESCRIPTION,'Integrated Business Management System')
 assert.equal(productBrand().name,'Tafiti AXIS')
 const i3=productBrand('i3')
 assert.equal(i3.wordmark,'I3 SOLUTIONS')
 assert.equal(i3.description,'Business Management System')
 assert.equal(i3.footer,'Powered by Tafiti Automate')
 assert.equal(productBrand().footer,i3.footer)
 assert.equal(productBrand('<script>').id,'tafiti')
 assert.equal(browserProductBrand().id,'tafiti')
})
test('branded host selection is independent and cannot leak to another tenant',()=>{
 assert.equal(resolveProductBrand(true,raw,'i3.example.test','tafiti').id,'i3')
 assert.equal(resolveProductBrand(true,raw,'hotel.example.test','i3').id,'tafiti')
 assert.equal(resolveProductBrand(true,raw,'unknown.example.test','i3').id,'tafiti')
 assert.equal(resolveProductBrand(true,'invalid','i3.example.test','i3').id,'tafiti')
 assert.equal(resolveProductBrand(true,raw,'i3.example.test:443','i3').id,'tafiti')
 assert.equal(resolveProductBrand(false,'','localhost','i3').id,'i3')
 assert.equal(resolveProductBrand(false,'','localhost',undefined).id,'tafiti')
 assert.equal(tenantRoute(JSON.stringify({'i3.example.test':{...base,brand:'<script>'}}),'i3.example.test','https://i3.example.test'),null)
})
test('brand configuration drives public and authenticated UI, documents and metadata',()=>{
 assert.match(src('../../screens/Login.tsx'),/useProductBrand\(\)/)
 assert.match(src('../../components/Sidebar.tsx'),/brand\.wordmark/)
 assert.match(src('../../screens/Launchpad.tsx'),/brand\.wordmark/)
 assert.match(src('../../screens/AppShell.tsx'),/brand\.footer/)
 assert.match(src('../../state/ProductBrandContext.tsx'),/document\.title=.*brand\.name/)
 assert.match(src('../../state/ProductBrandContext.tsx'),/document\.documentElement\.dataset\.productBrand=brand\.id/)
 assert.match(src('../../../app/product-brand/route.ts'),/Cache-Control':'no-store'/)
 assert.match(src('../../components/Header.tsx'),/new Notification\(browserProductBrand\(\)\.name/)
 assert.match(src('./retailDevices.ts'),/browserProductBrand\(\)\.wordmark/)
 assert.match(src('../../screens/HRPayrollWorkspace.tsx'),/browserProductBrand\(\)\.wordmark/)
 assert.match(src('../../features/enterprise/returnDocuments.ts'),/browserProductBrand\(\)\.name/)
})

test('runtime endpoint serves only the approved brand and disallows cached cross-host responses',async()=>{
 const previous={AXIS_SHARED_FRONTEND:process.env.AXIS_SHARED_FRONTEND,AXIS_TENANT_ROUTES:process.env.AXIS_TENANT_ROUTES,AXIS_PRODUCT_BRAND:process.env.AXIS_PRODUCT_BRAND}
 try{
  process.env.AXIS_SHARED_FRONTEND='1';process.env.AXIS_TENANT_ROUTES=raw;process.env.AXIS_PRODUCT_BRAND='i3'
  const i3=requestBrand(new Request('https://i3.example.test/product-brand',{headers:{host:'i3.example.test'}}))
  assert.deepEqual(await i3.json(),{brand:'i3'})
  assert.equal(i3.headers.get('cache-control'),'no-store')
  const hotel=requestBrand(new Request('https://hotel.example.test/product-brand',{headers:{host:'hotel.example.test'}}))
  assert.deepEqual(await hotel.json(),{brand:'tafiti'})
 }finally{for(const [key,value] of Object.entries(previous)){if(value===undefined)delete process.env[key];else process.env[key]=value}}
})

test('I3 is a text identity, not an independent color theme',()=>{
 assert.equal('primary' in productBrand('i3'),false)
 assert.equal('accent' in productBrand('i3'),false)
 assert.match(src('../../App.tsx'),/retailTheme = app\.screen !== 'login' && retailWorkspaceTheme\(app\.user, app\.route\)/)
 assert.doesNotMatch(src('../../App.tsx'),/retailWorkspaceTheme\(app\.user, app\.route\)\s*\|\|/)
 assert.doesNotMatch(src('../../i3-brand.css'),/(?:\bcolor\s*:|\bbackground(?:-color)?\s*:|--hotel-[\w-]+\s*:|#[a-f0-9]{3,8}\b)/i)
 assert.match(src('../../screens/Login.tsx'),/stopColor="#36514B"/)
 assert.match(src('../../screens/Login.tsx'),/stroke="#D4A62A"/)
 assert.doesNotMatch(src('../../screens/Login.tsx'),/brand\.accent|#102C44|#25516E|#B9D9EB/i)
})
