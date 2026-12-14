import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
const read=p=>readFileSync(new URL(p,import.meta.url),'utf8')
test('fluid enterprise primitives are screen-only and honor reduced motion',()=>{
 const css=read('../../fluid-enterprise.css')
 assert.match(css,/@media screen/)
 assert.match(css,/--axis-motion-drawer:180ms/)
 assert.match(css,/prefers-reduced-motion:reduce/)
 assert.match(css,/animation:none!important/)
 assert.match(read('../../../app/layout.tsx'),/import '..\/src\/fluid-enterprise.css'/)
})
test('slate palette stays stable and faint text is legible on mist',()=>{
 const css=read('../../hotel-slate-gold.css')
 assert.match(css,/--hotel-nav:#36514B/)
 assert.match(css,/--hotel-card-radius:8px;--hotel-control-radius:6px/)
 const lum=h=>h.match(/../g).map(x=>parseInt(x,16)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0)
 assert.ok((lum('EAF1F1')+.05)/(lum('536762')+.05)>=4.5)
})
test('read-only register filtering is debounced; selection tables keep explicit search',()=>{
 const table=read('../../components/EnterpriseTable.tsx')
 assert.match(table,/const automaticSearch=!onSelectionChange/)
 assert.match(table,/if\(!automaticSearch\|\|composing\|\|searchDraft===search\)return/)
 assert.match(table,/},250\)/)
 assert.match(table,/clearTimeout\(timer\)/)
 assert.match(table,/nativeEvent.isComposing/)
})
test('both drawers opt into shared focus restoration and busy-safe Escape',()=>{
 for(const name of ['FormDrawer','RecordDetailDrawer']){
  const drawer=read('../../components/'+name+'.tsx')
  assert.match(drawer,/useDrawerFocus\(drawerRef,/)
  assert.match(drawer,/aria-modal="true"/)
 }
 const hook=read('../../lib/useDrawerFocus.ts')
 assert.match(hook,/topModal\(\)!==panel/)
 assert.match(hook,/!state.current.busy/)
 assert.match(hook,/previous.focus\(\{preventScroll:true\}\)/)
})
