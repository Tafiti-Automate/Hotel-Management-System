import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const read=path=>readFileSync(new URL(path,import.meta.url),'utf8')
test('shared operational styles cannot depend on visiting a different role workspace',()=>{
 const layout=read('../../../app/layout.tsx')
 const base=layout.indexOf("import '../src/department-supply.css'")
 assert.ok(base>=0 && base<layout.indexOf("import '../src/hotel-ui-v2.css'"))
 assert.doesNotMatch(read('../../screens/DepartmentSupplyWorkspace.tsx'),/import ['"].*department-supply\.css/)
 const typography=read('../../operational-typography.css')
 assert.match(typography,/\.ds-form-grid > label\s*\{\s*display:flex;flex-direction:column/)
 assert.match(typography,/\.ds-read > strong\s*\{display:block/)
})
test('room board and reservation toolbar use explicit grid tracks instead of inherited flex direction',()=>{
 const fluid=read('../../fluid-enterprise.css')
 assert.match(fluid,/\.axis-reception-filters\s*\{\s*display:grid/)
 assert.match(fluid,/\.axis-room-board \.axis-reception-filters\{grid-template-columns:/)
 const view=read('../../screens/HospitalityWorkspaces.tsx')
 assert.match(view,/title="Confirm check-in"/)
 assert.match(view,/title="Cancel reservation\?"/)
 assert.match(view,/aria-label="Reservation register table"/)
})
test('shared shell and receiving refinement are screen-only; print definitions stay separate',()=>{
 const shell=read('../../shell-layout.css')
 assert.match(shell,/@media screen \{/)
 assert.match(shell,/\.neo-app-main > \.neo-header\s*\{\s*position:sticky/)
 const receiving=read('../../receiving-workspace.css')
 assert.match(receiving,/\.ds-receiving-detail/)
 assert.doesNotMatch(receiving,/\.grn-reference-page/)
})
