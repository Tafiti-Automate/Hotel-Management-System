import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readdirSync,readFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {join} from 'node:path'
import {confirmAction,promptAction,notifyAction,dialogPresentation,currentSystemDialog,resolveSystemDialog,setSystemDialogScope} from '../../lib/systemDialogs.ts'
test('system dialogs use clear discard and payment labels and preserve evidence limits',()=>{
 assert.equal(dialogPresentation('confirm','Close this form without saving?').confirmLabel,'Discard changes')
 assert.equal(dialogPresentation('confirm','Close this form without saving?').cancelLabel,'Keep editing')
 assert.equal(dialogPresentation('confirm','Confirm the physical cash count and close your till?').confirmLabel,'Close till')
 assert.equal(dialogPresentation('prompt','Why? (12+ characters)').minimum,12)
 assert.equal(dialogPresentation('prompt','Reason for reopening (at least 8 characters)').minimum,8)
 assert.equal(dialogPresentation('prompt','Amount to allocate (UGX)').inputMode,'decimal')
 assert.equal(dialogPresentation('prompt','Select receivable number:\n1. Test').inputMode,'numeric')
})
test('a dialog must be explicitly accepted in the original authenticated scope',async()=>{
 let token='fake-qa-token'
 globalThis.window={}
 globalThis.sessionStorage={getItem:()=>null}
 globalThis.localStorage={getItem:()=>token}
 try{
  assert.equal(await confirmAction('No host'),false)
  setSystemDialogScope('hotel')
  const first=confirmAction('Confirm this action?')
  const id=currentSystemDialog().id
  assert.equal(await confirmAction('Concurrent second action'),false)
  resolveSystemDialog(id,null)
  assert.equal(await first,false)
  const accepted=confirmAction('Approve?')
  resolveSystemDialog(currentSystemDialog().id,true)
  assert.equal(await accepted,true)
  const evidence=promptAction('Enter reason')
  resolveSystemDialog(currentSystemDialog().id,' Synthetic evidence ')
  assert.equal(await evidence,' Synthetic evidence ')
  const stale=confirmAction('Approve after scope change')
  setSystemDialogScope('retail')
  assert.equal(await stale,false)
  const signedOut=confirmAction('Confirm after token change')
  token='another-account'
  resolveSystemDialog(currentSystemDialog().id,true)
  assert.equal(await signedOut,false)
  const notice=notifyAction('Alert')
  resolveSystemDialog(currentSystemDialog().id,true)
  await notice
  assert.equal(currentSystemDialog(),null)
 }finally{
  setSystemDialogScope(null)
  delete globalThis.window;delete globalThis.sessionStorage;delete globalThis.localStorage
 }
})
test('frontend application contains no raw browser confirm, prompt or alert calls',()=>{
 const root=fileURLToPath(new URL('../../',import.meta.url))
 function files(dir){return readdirSync(dir,{withFileTypes:true}).flatMap(e=>e.isDirectory()?files(join(dir,e.name)):/\.(ts|tsx|js|jsx)$/.test(e.name)?[join(dir,e.name)]:[])}
 const call=/\bwindow\s*\.\s*(?:confirm|prompt|alert)\s*\(/
 for(const file of files(root))assert.ok(!call.test(readFileSync(file,'utf8')),file)
})
