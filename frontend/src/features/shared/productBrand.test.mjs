import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {PRODUCT_NAME,PRODUCT_DESCRIPTION,productBrand,browserProductBrand} from '../../lib/productBrand.ts'
import {resolveProductBrand} from '../../lib/productBrandRouting.ts'
import {tenantRoute} from '../../lib/tenantRouting.ts'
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
 assert.equal(i3.footer,'Integrity • Insights • Impact')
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
 assert.match(src('../../../app/layout.tsx'),/title: brand\.name/)
 assert.match(src('../../../app/layout.tsx'),/data-product-brand=\{brand\.id\}/)
 assert.match(src('../../components/Header.tsx'),/new Notification\(browserProductBrand\(\)\.name/)
 assert.match(src('./retailDevices.ts'),/browserProductBrand\(\)\.wordmark/)
 assert.match(src('../../screens/HRPayrollWorkspace.tsx'),/browserProductBrand\(\)\.wordmark/)
 assert.match(src('../../features/enterprise/returnDocuments.ts'),/browserProductBrand\(\)\.name/)
})
