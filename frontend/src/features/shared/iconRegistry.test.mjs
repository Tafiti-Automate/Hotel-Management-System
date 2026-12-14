import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {iconRegistry} from '../../components/Icon.tsx'
test('all role navigation icon tokens resolve to real Lucide components',()=>{
 const s=readFileSync(new URL('../../components/Sidebar.tsx',import.meta.url),'utf8')
 const names=[...s.matchAll(/\bicon\s*:\s*['"]([a-z0-9_]+)['"]/g)].map(m=>m[1])
 assert.ok(names.length>50)
 for(const name of names)assert.ok(Object.hasOwn(iconRegistry,name),'Missing sidebar icon: '+name)
})
test('semantically different operations no longer share a document fallback',()=>{
 for(const names of [['visibility','visibility_off'],['hotel','local_bar','local_laundry_service','pool'],['account_balance','payments','account_balance_wallet'],['inventory_2','warehouse','local_shipping'],['search','search_off'],['folder','description']]){
  assert.equal(new Set(names.map(n=>iconRegistry[n])).size,names.length)
 }
})
test('shared renderer uses vector SVGs without a font loading effect',()=>{
 const s=readFileSync(new URL('../../components/Icon.tsx',import.meta.url),'utf8')
 assert.match(s,/from 'lucide-react'/);assert.match(s,/strokeWidth=\{1\.8\}/)
 assert.doesNotMatch(s,/document\.fonts|missingGlyph|SAFE_ALIASES/)
})
