import {test} from 'node:test'
import assert from 'node:assert/strict'
import {connectionState} from './networkExperience.ts'
import {readFileSync} from 'node:fs'
test('browser recovery never implies confirmed data until a later server snapshot',()=>{
 assert.equal(connectionState(false,'live',null,100),'offline')
 assert.equal(connectionState(true,'live',200,100),'recovered')
 assert.equal(connectionState(true,'live',200,200),'recovered')
 assert.equal(connectionState(true,'live',200,201),'normal')
 assert.equal(connectionState(true,'offline',200,201),'server')
 assert.equal(connectionState(true,'live',null,100),'normal')
})
test('draft protection and unknown mutation outcome remain explicit',()=>{
 const form=readFileSync(new URL('../../components/FormDrawer.tsx',import.meta.url),'utf8')
 const api=readFileSync(new URL('../../lib/api.ts',import.meta.url),'utf8')
 assert.match(form,/seededTarget.current===f&&\(dirty.current\|\|saving.current\)/)
 assert.match(api,/operation outcome is unknown/)
 assert.match(api,/key=JSON\.stringify\(\[sessionGeneration,getToken\(\),key\]\)/)
})
