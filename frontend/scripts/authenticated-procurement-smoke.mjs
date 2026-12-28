// Real browser -> Next.js session/proxy -> authenticated Django -> synthetic AXIS fixture.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'

if (process.env.AXIS_DISPOSABLE_BROWSER_CI !== '1' || !process.env.AXIS_BROWSER_CI_PASSWORD) {
  throw new Error('Run only against the disposable local browser CI fixture.')
}
const origin = 'http://localhost:3000'
const browser = await chromium.launch({headless:true, timeout:30000})
const context = await browser.newContext({viewport:{width:1280,height:900}})
const page = await context.newPage()
page.setDefaultTimeout(30000)
page.setDefaultNavigationTimeout(30000)
await mkdir('visual-artifacts', {recursive:true})
const failures = []
const mutations = []
page.on('response', response => {
  if (response.url().startsWith(origin+'/api/') && response.status() >= 500) {
    failures.push(new URL(response.url()).pathname+': '+response.status())
  }
})
page.on('request', request => {
  const url = new URL(request.url())
  if (url.origin===origin && /\/api\/v1\/(purchase-orders|requisitions|requisition-items)\//.test(url.pathname)
    && ['POST','PUT','PATCH','DELETE'].includes(request.method())) mutations.push(url.pathname)
})
try {
  await page.goto(origin+'/login')
  await page.getByLabel('Username or email',{exact:true}).fill('qa-hotel-procurement')
  await page.getByLabel('Password',{exact:true}).fill(process.env.AXIS_BROWSER_CI_PASSWORD)
  const [session] = await Promise.all([
    page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session' && r.request().method()==='POST'),
    page.getByRole('button',{name:'LOGIN',exact:true}).click(),
  ])
  assert.equal(session.status(),200)
  const actions=page.getByRole('region',{name:'Procurement next actions'})
  await actions.waitFor()
  await actions.getByRole('heading',{name:'Your next action'}).waitFor()
  await actions.getByText('Approved purchase requests',{exact:true}).first().waitFor()
  const next=actions.getByTestId('procurement-next-action')
  await next.waitFor()
  await page.screenshot({path:'visual-artifacts/real-procurement-dashboard.png',fullPage:true})
  await next.click()
  const ready=page.getByRole('button',{name:'Prepare LPO for QA-PR-READY',exact:true})
  await ready.waitFor()
  await ready.click()
  const tracker=page.getByRole('region',{name:'Request progress'})
  await tracker.waitFor()
  for (const stage of ['Request','Approval','Purchase','Delivery','Completed']) {
    await tracker.getByText(stage,{exact:true}).waitFor()
  }
  await tracker.locator('[aria-current="step"]').getByText('Purchase',{exact:true}).waitFor()
  await page.getByText('QA-PR-READY',{exact:false}).first().waitFor()
  await page.getByText('Synthetic procurement article',{exact:true}).first().waitFor()
  await page.getByRole('button',{name:'Create LPO',exact:true}).waitFor()
  await page.screenshot({path:'visual-artifacts/real-procurement-lpo-handoff.png',fullPage:true})
  await page.emulateMedia({reducedMotion:'reduce'})
  await page.setViewportSize({width:390,height:844})
  await page.waitForFunction(() => {
    const main=document.querySelector('.neo-app-main')
    const sidebar=document.querySelector('.neo-sidebar')
    return !!main && main.getBoundingClientRect().left<=2 && (!sidebar || sidebar.getBoundingClientRect().right<=2)
  })
  const queues=page.getByRole('group',{name:'Procurement queues'})
  await queues.getByRole('button',{name:/Prepare LPO/}).waitFor()
  assert.equal(await queues.getByRole('button',{name:/Prepare LPO/}).getAttribute('aria-pressed'),'true')
  assert.ok(await queues.locator('.axis-operational-queue-copy strong').count()>0,'Redesigned queue labels exist')
  assert.equal(await queues.locator('.axis-operational-queue-copy strong').evaluateAll(labels=>labels.every(label=>label.scrollWidth<=label.clientWidth+1 && label.scrollHeight<=label.clientHeight+1 && getComputedStyle(label).whiteSpace!=='nowrap')),true,'All mobile queue labels must be fully readable without truncation')
  await tracker.waitFor()
  await tracker.getByText('Purchase',{exact:true}).waitFor()
  await page.screenshot({path:'visual-artifacts/real-procurement-lpo-mobile.png',fullPage:true})
  await page.getByRole('button',{name:'Back to supplier review'}).click()
  await page.getByRole('region',{name:'Request progress'}).waitFor()
  await page.getByText('QA-PR-READY',{exact:false}).first().waitFor()
  assert.deepEqual(mutations,[], 'Opening, navigating and previewing a requisition must not create a purchase order or edit records')
  assert.deepEqual(failures,[], 'Unexpected API 5xx while navigating the real procurement workflow')
  console.log('Real browser procurement dashboard action, selected requisition handoff, mobile tracker and no purchase mutation passed.')
} catch(error) {
  await page.screenshot({path:'visual-artifacts/real-procurement-failure.png',fullPage:true}).catch(()=>{})
  throw error
} finally {
  await context.close()
  await browser.close()
}
