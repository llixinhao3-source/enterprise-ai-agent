// Run against the standalone file. No server, API credentials or network required.
const assert = require('node:assert/strict')
const {pathToFileURL} = require('node:url')
const {resolve} = require('node:path')
const {chromium} = require('playwright-core')

async function verify(browser, width) {
  const page = await browser.newPage({viewport:{width,height:950},offline:true})
  const errors=[]
  page.on('pageerror', e=>errors.push(e.message))
  page.setDefaultTimeout(10000)
  await page.goto(pathToFileURL(resolve(__dirname,'../public-demo/index.html')).href)
  const tour=page.locator('.journey')
  const next=tour.locator('.primary:visible')
  const fits=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await next.waitFor()
  await fits()
  assert.ok(await tour.locator('.steps button').nth(1).isDisabled())
  await next.click()
  await next.click()
  await next.click()
  assert.match(await tour.innerText(),/还差一票/)
  assert.match(await tour.locator('.lane').nth(1).innerText(),/未执行/)
  await next.click()
  await next.click()
  const overview=tour.locator('.overview')
  assert.match(await overview.innerText(),/408\.00/)
  await overview.getByText('全部配对',{exact:true}).click()
  assert.match(await overview.innerText(),/480\.00/)
  await fits()
  await overview.getByText('核对投入与收益 →').click()
  assert.match(await page.locator('.impact .headline').innerText(),/480\.00/)
  await page.locator('.back').click()
  await overview.getByText('查看任务诊断 →').click()
  await page.locator('.studioTrace[open]').waitFor()
  await page.locator('.back').click()
  await next.click()
  for(const item of await tour.locator('.map button').all()){
    await item.click()
    assert.match(await tour.locator('.explain').innerText(),/\.py/)
    await fits()
  }
  assert.equal(await tour.locator('.evidenceRow:visible').count(),2)
  await next.click()
  for(const item of await tour.locator('.choices button').all()){
    await item.click()
    for(const [i,expected] of ['可提交','待补充','已暂停'].entries()){
      await tour.locator('.trials button').nth(i).click()
      assert.equal(await tour.locator('.outcome strong').innerText(),expected)
      await fits()
    }
  }
  await next.click()
  assert.match(await tour.locator('.closing').innerText(),/2 \/ 2/)
  await next.click()
  assert.ok(await tour.locator('.steps button').nth(1).isDisabled())
  assert.deepEqual(errors,[])
  await page.close()
  console.log('PASS offline walkthrough',width)
}

async function main(){
  const browser=await chromium.launch({channel:'chrome'})
  try {for(const width of [1280,390,320])await verify(browser,width)}
  finally{await browser.close()}
}
main().catch(error=>{console.error(error);process.exitCode=1})
