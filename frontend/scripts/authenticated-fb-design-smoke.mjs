import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
if(process.env.AXIS_DISPOSABLE_BROWSER_CI!=='1'||!process.env.AXIS_BROWSER_CI_PASSWORD)throw new Error('Disposable browser CI only')
const origin='http://localhost:3000',password=process.env.AXIS_BROWSER_CI_PASSWORD
const browser=await chromium.launch({headless:true,timeout:30000})
await mkdir('visual-artifacts',{recursive:true})
const failures=[]
async function login(username,viewport={width:1280,height:900}){
 const context=await browser.newContext({viewport})
 const page=await context.newPage();page.setDefaultTimeout(30000)
 page.on('response',r=>{if(r.url().startsWith(origin+'/api/')&&r.status()>=500)failures.push(new URL(r.url()).pathname+': '+r.status())})
 await page.goto(origin+'/login')
 await page.getByLabel('Username or email',{exact:true}).fill(username)
 await page.getByLabel('Password',{exact:true}).fill(password)
 const [session]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/session'&&r.request().method()==='POST'),page.getByRole('button',{name:'LOGIN',exact:true}).click()])
 assert.equal(session.status(),200)
 await page.getByRole('button',{name:'Operating workspace'}).filter({hasText:'Hotel'}).waitFor()
 return {context,page}
}
const picture=Buffer.from('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAUABQDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDz+iiioPACiiigAooooAKKKKAP/9k=','base64')
let current
try{
 current=await login('qa-hotel-controller',{width:1280,height:900})
 const cc=current.page
 await cc.evaluate(()=>window.dispatchEvent(new Event('tafiti-sidebar-open')))
 await cc.getByLabel('Find a menu').fill('Points of Sale Management')
 const nav=cc.getByRole('navigation',{name:'Primary navigation'})
 await nav.getByRole('button',{name:'Points of Sale Management',exact:true}).click()
 await cc.locator('.neo-workspace[data-route="pos-menu-management"]').waitFor()
 const card=cc.getByRole('button',{name:'View QA catalogue grilled chicken',exact:true})
 await card.waitFor()
 await cc.getByRole('button',{name:'List',exact:true}).click()
 await cc.getByText('QA catalogue grilled chicken',{exact:true}).waitFor()
 await cc.getByRole('button',{name:'Grid',exact:true}).click()
 await card.click()
 const drawer=cc.getByRole('dialog',{name:'Menu item editor'})
 await drawer.getByLabel('Subcategory',{exact:true}).fill('Grills')
 await drawer.getByLabel('Menu photograph').setInputFiles({name:'qa-dish.jpg',mimeType:'image/jpeg',buffer:picture})
 await drawer.getByLabel('Approved change reason').fill('Approved sample menu photograph and subcategory')
 cc.once('dialog',d=>d.accept())
 const [saved]=await Promise.all([cc.waitForResponse(r=>/hospitality-menu-management\/.*\/details\/?$/.test(new URL(r.url()).pathname)&&r.request().method()==='POST'),drawer.getByRole('button',{name:'Save changes',exact:true}).click()])
 assert.equal(saved.status(),200,await saved.text())
 await drawer.getByText('Menu changes saved. Existing order prices are unchanged.',{exact:true}).waitFor()
 await drawer.locator('.axis-menu-photo img').waitFor()
 await cc.screenshot({path:'visual-artifacts/real-fb-menu-editor.png',fullPage:true})
 await drawer.getByRole('button',{name:'Close',exact:true}).click()
 await cc.getByRole('button',{name:'Subcategories',exact:true}).click()
 await cc.getByText('Grills',{exact:true}).last().waitFor()
 await cc.getByRole('button',{name:'Menu items',exact:true}).click()
 await card.waitFor()
 await cc.screenshot({path:'visual-artifacts/real-fb-menu-grid.png',fullPage:true})
 await current.context.close();current=undefined

 current=await login('qa-hotel-waiter',{width:390,height:844})
 const waiter=current.page
 await waiter.locator('.neo-workspace[data-route="bar-pos"]').waitFor()
 const open=waiter.getByRole('button',{name:/QA table ASSIGNED.*Open order/})
 await open.waitFor()
 await waiter.getByRole('button',{name:/Available test table.*Available/}).waitFor()
 await waiter.screenshot({path:'visual-artifacts/real-fb-floor-mobile.png',fullPage:true})
 await open.click()
 await waiter.getByText('QA catalogue grilled chicken',{exact:true}).waitFor()
 await waiter.locator('.hs-selling-product').filter({hasText:'QA catalogue grilled chicken'}).locator('img').waitFor()
 const [requested]=await Promise.all([waiter.waitForResponse(r=>/request-table-bill\/?$/.test(new URL(r.url()).pathname)&&r.request().method()==='POST'),waiter.getByRole('button',{name:'Request bill',exact:true}).click()])
 assert.equal(requested.status(),200,await requested.text())
 await waiter.getByRole('button',{name:'Bill requested',exact:true}).waitFor()
 await waiter.getByRole('button',{name:/^TABS/}).click()
 await waiter.getByRole('button',{name:/QA table ASSIGNED.*Bill requested/}).waitFor()
 assert.ok(await waiter.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Floor plan fits mobile')
 await waiter.screenshot({path:'visual-artifacts/real-fb-table-requested.png',fullPage:true})
 assert.deepEqual(failures,[])
 console.log('Real F&B browser verified menu grid/list, photo/subcategory save, scoped POS photo, table selection and bill-request handoff.')
}finally{if(current)await current.context.close();await browser.close()}
