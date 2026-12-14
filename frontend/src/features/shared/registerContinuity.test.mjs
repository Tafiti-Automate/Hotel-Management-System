import {test} from 'node:test'
import assert from 'node:assert/strict'
import {workspaceScope,readRegisterView,writeRegisterView,readWorkspaceScroll,writeWorkspaceScroll,clearRegisterViews} from './registerContinuity.ts'
import {readFileSync} from 'node:fs'
const identity={id:'qa',role:'Store Keeper',branchId:'p1',departmentId:'stores',isSuperuser:false,permissions:['b','a']}
test('view scope includes generation, identity, role, property, permissions and route',()=>{
 const a=workspaceScope(1,identity,'Main','orders')
 assert.equal(a,workspaceScope(1,{...identity,permissions:['a','b']},'Main','orders'))
 for(const b of [workspaceScope(2,identity,'Main','orders'),workspaceScope(1,{...identity,id:'other'},'Main','orders'),workspaceScope(1,{...identity,permissions:[]},'Main','orders'),workspaceScope(1,identity,'Other','orders'),workspaceScope(1,identity,'Main','grns')])assert.notEqual(a,b)
})
test('register preferences and scroll are bounded and cleared on session reset',()=>{
 clearRegisterViews()
 const state={sortKey:'date',sortDirection:'asc',statusFilter:'Pending',dateFrom:'',dateTo:'',page:2,hiddenColumns:[],supplierFilter:'',articleFilter:'',categoryFilter:'',filterKey:''}
 writeRegisterView('p1',state);writeWorkspaceScroll('p1',{document:100,workspace:40})
 assert.equal(readRegisterView('p1').page,2);assert.equal(readRegisterView('p2'),undefined)
 assert.equal(readWorkspaceScroll('p1').workspace,40)
 for(let i=0;i<80;i++)writeRegisterView('other'+i,state)
 assert.equal(readRegisterView('p1'),undefined)
 clearRegisterViews();assert.equal(readWorkspaceScroll('p1'),undefined)
})
test('navigation and dirty form protections remain connected',()=>{
 const form=readFileSync(new URL('../../components/FormDrawer.tsx',import.meta.url),'utf8')
 const ctx=readFileSync(new URL('../../state/AppContext.tsx',import.meta.url),'utf8')
 assert.match(form,/Discard unsaved changes/)
 assert.match(form,/beforeunload/)
 assert.match(form,/onChangeCapture/)
 assert.match(ctx,/if\(!canNavigate\(\)\)/)
 assert.match(ctx,/clearRegisterViews\(\)/)
})
