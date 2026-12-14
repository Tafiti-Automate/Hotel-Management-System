import {test} from 'node:test'
import assert from 'node:assert/strict'
import {requiresSharedSnapshot,workspaceAvailable,workspaceStatus} from './workspaceIsolation.ts'
import {readFileSync} from 'node:fs'
test('independent routes use verified core without treating partial snapshots as complete',()=>{
 for(const route of ['bar-pos','security-centre','housekeeping-centre','front-desk-reservations','ledgers','batches']){
  assert.equal(requiresSharedSnapshot(route),false)
  assert.equal(workspaceAvailable(route,'none'),false)
  assert.equal(workspaceAvailable(route,'core'),true)
  assert.equal(workspaceStatus(route,'core','offline',123),'live')
 }
 for(const route of ['dashboard','hr-dashboard','items','workflow-pay','unknown']){
  assert.equal(requiresSharedSnapshot(route),true)
  assert.equal(workspaceAvailable(route,'core'),false)
  assert.equal(workspaceAvailable(route,'full'),true)
  assert.equal(workspaceStatus(route,'core','offline',123),'offline')
 }
})
test('session and property core are confirmed before an optional shared snapshot',()=>{
 const ctx=readFileSync(new URL('../../state/AppContext.tsx',import.meta.url),'utf8')
 assert.match(ctx,/core=await fetchWorkspaceCore\(\)/)
 assert.match(ctx,/if\(!requiresSharedSnapshot\(routeRef.current\)\)/)
 assert.match(ctx,/applyBackendData\(\{branches:core.branches\},verified\)/)
 const shell=readFileSync(new URL('../../screens/AppShell.tsx',import.meta.url),'utf8')
 assert.match(shell,/!workspaceAvailable\(route,app.apiSnapshotMode\)/)
 assert.match(shell,/!app.apiCoreSyncedAt/)
})
