import {test} from 'node:test'
import assert from 'node:assert/strict'
import {workspaceScope,readRegisterView,writeRegisterView,readWorkspaceScroll,writeWorkspaceScroll,clearRegisterViews} from './registerContinuity.ts'
import {readFileSync} from 'node:fs'
import {runGuardedNavigation} from './navigationGuard.ts'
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
 assert.match(form,/addEventListener\('hotel:before-navigation',guard\)/)
 assert.match(ctx,/CustomEvent\('hotel:before-navigation',\{cancelable:true,detail:\{resume,requestId\}\}\)/)
 assert.match(ctx,/runGuardedNavigation\(canNavigate,action,captureSessionGuard\(\)\)/)
 assert.match(ctx,/runGuardedNavigation\(canNavigate,resume,valid\)/)
 assert.match(ctx,/navTo: \(route, label, focus\) => \{[\s\S]*?guardNavigation\(/)
 assert.match(ctx,/clearRegisterViews\(\)/)
})

test('navigation runs immediately once when all guards permit it',()=>{
 let actions=0,dispatches=0,resume
 assert.equal(runGuardedNavigation(cb=>{resume=cb;dispatches++;return true},()=>actions++,()=>true),true)
 resume();resume()
 assert.equal(actions,1);assert.equal(dispatches,1)
})
test('canceled navigation retries every guard after confirmation and runs once',()=>{
 let actions=0,dispatches=0,resume,cartDirty=true,formDirty=true
 const dispatch=cb=>{resume=cb;dispatches++;return !cartDirty&&!formDirty}
 assert.equal(runGuardedNavigation(dispatch,()=>actions++,()=>true),false)
 const first=resume
 assert.equal(actions,0)
 cartDirty=false;first()
 assert.equal(dispatches,2);assert.equal(actions,0,'Another dirty form still vetoes navigation')
 formDirty=false;resume();resume();first()
 assert.equal(dispatches,3);assert.equal(actions,1)
})
test('cancel and a changed session cannot resume a deferred navigation',()=>{
 let actions=0,dispatches=0,resume,current=true,permitted=false
 assert.equal(runGuardedNavigation(cb=>{resume=cb;dispatches++;return permitted},()=>actions++,()=>current),false)
 assert.equal(actions,0)
 current=false;permitted=true;resume()
 assert.equal(actions,0);assert.equal(dispatches,1)
})

test('deferred navigation maintains a unique request identity through every replay',()=>{
 const ids=[];let resume,done=false
 runGuardedNavigation((again,id)=>{ids.push(id);resume=again;return ids.length===2},()=>{done=true},()=>true)
 resume()
 assert.equal(done,true);assert.equal(ids.length,2);assert.equal(ids[0],ids[1])
 runGuardedNavigation((again,id)=>{ids.push(id);return true},()=>{},()=>true)
 assert.notEqual(ids[2],ids[0])
})
