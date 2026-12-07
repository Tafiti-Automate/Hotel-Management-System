import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {PRODUCT_NAME,PRODUCT_DESCRIPTION} from '../../lib/productBrand.ts'
const src=(path)=>readFileSync(new URL(path,import.meta.url),'utf8')
test('Tafiti AXIS is the public identity across login, navigation and metadata',()=>{
 assert.equal(PRODUCT_NAME,'Tafiti AXIS')
 assert.equal(PRODUCT_DESCRIPTION,'Integrated Business Management System')
 assert.match(src('../../screens/Login.tsx'),/Tafiti <b>AXIS<\/b>/)
 assert.match(src('../../components/Sidebar.tsx'),/Tafiti AXIS/)
 assert.match(src('../../screens/Launchpad.tsx'),/PRODUCT_NAME/)
 assert.match(src('../../../app/layout.tsx'),/title: PRODUCT_NAME/)
 assert.match(src('../../components/Header.tsx'),/new Notification\('Tafiti AXIS'/)
})
