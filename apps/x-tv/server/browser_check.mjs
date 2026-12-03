// Real browser events on an anonymous loopback fixture, never on a viewer's account.
import { createRequire } from 'node:module';
import assert from 'node:assert/strict';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT || 'playwright');
const origin = process.env.ORIGIN;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const browser = await chromium.launch({executablePath:process.env.CHROME || undefined, headless:true});
try {
  const context = await browser.newContext({viewport:{width:1920,height:1080}, serviceWorkers:'block'});
  const escaped=[];
  await context.route('**/*', r => {
    if (new URL(r.request().url()).origin === origin) return r.continue();
    escaped.push(r.request().url()); return r.abort();
  });
  const page = await context.newPage();
  const sent=[];
  page.on('request', r=>{ if(new URL(r.url()).pathname==='/api/x/action') sent.push(r.postDataJSON()); });
  const go=async()=>{
    await page.goto(origin + '/');
    await page.locator('article.is-selected').first().waitFor({timeout:5000}).catch(async e=>{ console.error(await page.locator('body').innerText()); throw e; });
    assert(!/DÉMO/.test(await page.locator('body').innerText()));
  };
  const post='1900000000000000001';
  const state=page.locator(`article[data-post-id="${post}"] [data-kind="bookmark"]`).first();
  const focus=()=>page.evaluate(()=>document.activeElement.dataset.kind);
  await go(); assert.equal(await state.getAttribute('data-state'),'off');
  await page.keyboard.press('ArrowRight'); assert.equal(await focus(),'like');
  await page.keyboard.press('Enter');
  await page.keyboard.press('ArrowRight'); assert.equal(await focus(),'bookmark');
  await page.keyboard.down('Enter'); await page.keyboard.down('Enter'); await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  await page.waitForFunction(id=>document.querySelector(`article[data-post-id="${id}"] [data-kind="bookmark"]`)?.dataset.state==='on',post);
  assert.deepEqual(sent,[{postId:post,kind:'bookmark',desired:true}]);
  await go(); assert.equal(await state.getAttribute('data-state'),'on');
  assert.deepEqual(escaped,[]);
  console.log('PASS: closed Like sends nothing; held OK sends one bookmark; reopened fixture shows saved state.');
} finally { await browser.close(); }
