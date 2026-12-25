// Real UI -> Next proxy -> authenticated Django -> disposable database.
// No route mocks, production logins, or live records are used.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'

if (process.env.AXIS_DISPOSABLE_BROWSER_CI !== '1' || !process.env.AXIS_BROWSER_CI_PASSWORD) {
  throw new Error('Run only against the disposable local browser CI fixture.')
}
const origin = 'http://localhost:3000'
const route = '/admin/usage-groups'
const HOTEL = '22222222-2222-4222-8222-222222222222'
const MARKET = '33333333-3333-4333-8333-333333333333'
let stage = 'starting Chromium'
const watchdog = setTimeout(() => { console.error('Authenticated form smoke exceeded 180 seconds at: ' + stage); process.exit(1) }, 180000)
watchdog.unref()
const progress = value => { stage = value; console.log('Authenticated form: ' + value) }
const browser = await chromium.launch({ headless: true, timeout: 30000 })
const context = await browser.newContext({ viewport: { width: 1280, height: 900 } })
const page = await context.newPage()
page.setDefaultTimeout(30000)
page.setDefaultNavigationTimeout(30000)
await mkdir('visual-artifacts', { recursive: true })
const failures = []
page.on('response', response => {
  if (response.url().startsWith(origin + '/api/') && response.status() >= 500) {
    failures.push(new URL(response.url()).pathname + ': ' + response.status())
  }
})
const chip = () => page.getByRole('button', { name: 'Operating workspace' })
const group = name => page.locator('.mc-list-row').filter({ hasText: name })
async function openGroups() {
  const navigation = page.getByRole('navigation', { name: 'Primary navigation' })
  await navigation.waitFor()
  const search = page.getByRole('searchbox', { name: 'Find a menu' })
  if (await search.isVisible()) await search.fill('Usage Groups')
  await navigation.getByRole('button', { name: 'Usage Groups', exact: true }).click()
  await page.getByRole('heading', { name: 'Usage groups', exact: true }).waitFor()
  await page.getByRole('heading', { name: 'Configured groups', exact: true }).waitFor()
}
async function create(name, expectedBranch, expectedStatus = 201) {
  progress('submitting ' + name + ' expecting HTTP ' + expectedStatus)
  await page.locator('.mc-form[aria-busy="false"]').waitFor()
  await page.getByLabel('Group name *', { exact: true }).fill(name)
  await page.getByLabel('Description', { exact: true }).fill('Synthetic regression evidence')
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/usage-groups/' && r.request().method() === 'POST'),
    page.getByRole('button', { name: 'Save usage group', exact: true }).click(),
  ])
  if (response.status() !== expectedStatus) assert.equal(response.status(), expectedStatus, await response.text())
  if (expectedStatus === 201) {
    const result = await response.json()
    assert.equal(result.name, name)
    assert.equal(result.branch, expectedBranch)
    await group(name).waitFor()
    // List refresh completes before the create handler clears the inputs.
    // This must be a user-visible locked form, not a chance to lose fresh edits.
    await page.waitForFunction(() => {
      const input = document.querySelector('.mc-form input[required]')
      return input instanceof HTMLInputElement && !input.disabled && input.value === ''
    })
    return result.id
  }
}
async function switchTo(sectorLabel) {
  await chip().click()
  await page.getByRole('option', { name: new RegExp(sectorLabel) }).click()
  await chip().filter({ hasText: sectorLabel }).waitFor()
}
try {
  progress('opening actual login')
  await page.goto(origin + '/login')
  await page.getByLabel('Username or email', { exact: true }).fill('qa-hotel-controller')
  await page.getByLabel('Password', { exact: true }).fill(process.env.AXIS_BROWSER_CI_PASSWORD)
  const [session] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api/session' && r.request().method() === 'POST'),
    page.getByRole('button', { name: 'LOGIN', exact: true }).click(),
  ])
  if (session.status() !== 200) assert.equal(session.status(), 200, await session.text())
  progress('secure session registered')
  await chip().filter({ hasText: 'Hotel' }).waitFor()
  progress('creating hotel usage group')
  await openGroups()
  await create('Synthetic hotel waste', HOTEL)
  await create('Synthetic hotel waste', HOTEL, 400)
  // Reload the application entry point and use actual role navigation again.
  // The server must retain exactly one group, independent of the prior modal.
  await page.goto(origin + '/')
  await openGroups()
  await group('Synthetic hotel waste').waitFor()
  assert.equal(await group('Synthetic hotel waste').count(), 1)

  progress('switching into supermarket')
  await switchTo('Supermarket')
  await openGroups()
  await page.getByText('No usage groups are configured for this property.', { exact: true }).waitFor()
  assert.equal(await group('Synthetic hotel waste').count(), 0)
  progress('creating supermarket usage group')
  const retailId = await create('Synthetic market waste', MARKET)
  const [deactivated] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/usage-groups/' + retailId + '/' && r.request().method() === 'PATCH'),
    group('Synthetic market waste').getByRole('button', { name: 'Deactivate', exact: true }).click(),
  ])
  if (deactivated.status() !== 200) assert.equal(deactivated.status(), 200, await deactivated.text())
  assert.equal((await deactivated.json()).is_active, false)
  await group('Synthetic market waste').getByRole('button', { name: 'Activate', exact: true }).waitFor()
  await page.locator('.mc-form[aria-busy="false"]').waitFor()
  await page.screenshot({ path: 'visual-artifacts/real-market-usage-groups.png', fullPage: true })

  progress('switching back and verifying isolation')
  await switchTo('Hotel')
  await openGroups()
  await group('Synthetic hotel waste').waitFor()
  assert.equal(await group('Synthetic market waste').count(), 0)
  await page.screenshot({ path: 'visual-artifacts/real-hotel-usage-groups.png', fullPage: true })
  progress('checking authenticated direct deep link')
  const deepLink = await page.goto(origin + route)
  assert.equal(deepLink?.status(), 200, 'Authenticated deep link must resolve without a server error')
  await page.getByRole('heading', { name: 'Usage groups', exact: true }).waitFor()
  await group('Synthetic hotel waste').waitFor()
  assert.deepEqual(failures, [], 'Unexpected API 5xx during the actual browser operation')
  console.log('Real browser authenticated usage groups: create, duplicate rejection, switch, deactivate, isolation passed.')
} catch (error) {
  await page.screenshot({ path: 'visual-artifacts/real-form-failure.png', fullPage: true }).catch(() => {})
  throw error
} finally {
  await context.close()
  await browser.close()
  clearTimeout(watchdog)
}
