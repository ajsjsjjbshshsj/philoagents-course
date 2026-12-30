// Browser requests stay on loopback. Opt in explicitly to the metered preview.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const path = require('node:path');
const {randomUUID} = require('node:crypto');
const live = process.env.ROUNDTABLE_LIVE === '1';
const site = 'http://127.0.0.1:' + Number(live ? process.env.PHASE2_LIVE_PORT : process.env.PHASE2_SANDBOX_PORT || 18962);

async function testProtocol(){
  const post = (route,body,token) => fetch(site+route,{
    method:'POST', redirect:'error', headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},
    body:JSON.stringify(body)
  });
  const player = await (await post('/session',{player_id:randomUUID()})).json();
  const peer = await (await post('/session',{player_id:randomUUID()})).json();
  assert.equal((await post('/roundtable',{})).status,401);
  const cmd={action:'open',text:'重复测试',guests:['socrates','marx'],revision:0};
  const calls=await Promise.all([post('/roundtable',cmd,player.token),post('/roundtable',cmd,player.token)]);
  assert.deepEqual(calls.map(r=>r.status).sort(),[200,409]);
  assert.equal((await (await post('/roundtable',{player_id:player.player_id},peer.token)).json()).room,null);
  const read=await (await post('/roundtable',{},player.token)).json();
  assert.equal(read.room.lines.length,1);
  assert.equal((await post('/roundtable',{action:'next',revision:0},player.token)).status,409);
  assert.equal((await post('/roundtable',{action:'next',revision:1,lines:[]},player.token)).status,422);
  console.log('PASS authentication, session isolation, concurrent double click, stale revision and forged lines');
}
async function test(){
  const browser = await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
  const page = await browser.newPage({viewport:{width:1320,height:800}});
  const panel = page.locator('#roundtable');
  const flow = panel.locator('article');
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(live ? 85000 : 17000);
  await page.route('**/*',route=>route.request().url().startsWith(site+'/')?route.continue():route.abort());
  async function shot(name) {
    if (process.env.DAILY_SCREEN) await page.screenshot({
      path:path.join(process.env.DAILY_SCREEN,'table-'+name+(live ? '-live' : '')+'.png')
    });
  }
  async function open(){
    assert.match(await page.innerText('#start-btn'), live ? /真实对话/ : /本地模拟回复/);
    await page.click('#start-btn');
    await page.click('#roundtable-open');
    await panel.getByText(live ? /最多十二次发言/ : /本机模拟/).waitFor();
  }
  const seats = async () => flow.evaluateAll(items=>items.map(i=>i.dataset.author));
  const input = panel.getByLabel('我的发言');
  async function comparison(count) {
    const preview = page.locator('.inscription-preview');
    const toggle = page.locator('.inscription input');
    await flow.first().locator('.rt-pick').click();
    await panel.locator('.rt-compare').click();
    await page.waitForFunction(()=>document.querySelector('.inscription-preview')?.naturalWidth===1080);
    assert.equal(await preview.evaluate(el=>el.naturalHeight),1440);
    const url = await preview.getAttribute('src');
    const link = page.locator('.inscription a');
    assert.equal(await link.getAttribute('download'),'philoagents-roundtable.png');
    const download = page.waitForEvent('download');
    await link.click();
    const png = await download;
    if (process.env.DAILY_SCREEN) await png.saveAs(path.join(process.env.DAILY_SCREEN,'table-print-'+count+(live?'-live':'')+'.png'));
    assert.equal(await png.failure(),null);
    await toggle.check();
    await page.waitForFunction(last=>{
      const img=document.querySelector('.inscription-preview');
      return img.src!==last && img.naturalWidth===1080;
    },url);
    await page.click('.inscription .cancel');
  }
  try {
    await page.goto(site+'/3d.html?quality=low');
    await open();
    assert.equal(await panel.evaluate(d=>getComputedStyle(d).display),'flex');
    if (!live) await testProtocol();
    await page.waitForFunction(()=>[...document.querySelectorAll('.rt-seats img')].every(i=>i.naturalWidth));
    await shot('invite');
    assert.equal(await panel.locator('[data-seat]').count(),12);
    if (!live) {
      for (const [width,height] of [[844,390],[390,844]]) {
        await page.setViewportSize({width,height});
        await shot('invite-'+width);
        assert(await panel.evaluate(d=>d.scrollWidth<=d.clientWidth+1&&d.scrollHeight<=d.clientHeight+1));
      }
      await page.setViewportSize({width:1320,height:800});
      await panel.locator('[data-seat=plato]').click();
      assert.match(await panel.locator('.rt-status').innerText(),/三席已满/);
      await panel.locator('.rt-clear').click();
      for(const id of ['socrates','marx','nietzsche'])await panel.locator('[data-seat='+id+']').click();
    }
    await panel.locator('[data-seat=marx]').click();
    await panel.locator('[data-seat=nietzsche]').click();
    assert(await panel.locator('.rt-start .rt-primary').isDisabled());
    await panel.locator('[data-seat=marx]').click();
    await panel.locator('[data-seat=nietzsche]').click();
    await panel.locator('.rt-start .rt-primary').click();
    await flow.nth(2).waitFor();
    assert.deepEqual(await seats(),['socrates','marx','nietzsche']);
    await page.waitForTimeout(390);
    await shot('trio');
    await panel.locator('[data-seat=marx]').click();
    await panel.locator('input[type=checkbox]').check();
    await input.fill('我觉得能准时下班就是自由。');
    await panel.locator('.rt-speak button').click();
    await flow.nth(3).waitFor();
    assert.equal((await seats())[3],'marx');
    if (live) {
      const lines = await flow.locator('p').allTextContents();
      assert.equal(new Set(lines).size,4);
      assert(!lines.some(t=>/[<>{}【】]|reasoning_content|^玩家，/.test(t)));
      console.log('Three speakers and a direct challenge', lines);
      await panel.locator('.rt-end').click();
      await panel.locator('.rt-summary').waitFor();
      await shot('summary');
      assert.equal(await flow.count(),3);
      await comparison(3);
      assert.deepEqual(errors,[]);
      return;
    }
    assert.match(await flow.last().innerText(),/准时下班/);
    await panel.locator('.rt-auto').click();
    await flow.nth(4).waitFor();
    await panel.locator('.rt-auto').click();
    await page.waitForTimeout(2000);
    assert.equal(await flow.count(),5);
    for(const [width,height] of [[844,390],[390,844]]){
      await page.setViewportSize({width,height});
      assert(await panel.evaluate(d=>d.scrollWidth<=d.clientWidth+1&&d.scrollHeight<=d.clientHeight+1));
      assert(await input.evaluate(i=>i.getBoundingClientRect().bottom<=innerHeight));
      await shot('mobile-'+width);
    }
    await page.setViewportSize({width:1320,height:800});
    await page.reload();
    await open();
    assert.equal(await flow.count(),5);
    await panel.locator('.rt-end').click();
    await panel.locator('.rt-summary').waitFor();
    assert.equal(await flow.count(),3);
    await shot('summary');
    await comparison(3);
    await flow.first().getByText('刻入石板').click();
    await page.click('.inscription .engrave');
    await page.waitForFunction(()=>document.querySelector('.inscription-preview')?.naturalWidth===1080);
    await page.click('.inscription .cancel');
    page.once('dialog',d=>d.accept());
    await flow.first().getByText('记入札记').click();
    await page.getByText(/请先与这位哲学家单聊/).waitFor();
    const visitBook = async () => {
      await panel.locator('.rt-close').click();
      await page.click('#choose');
      await page.click('#visitors [data-person="socrates"]');
      await page.locator('#philo-chat-input').waitFor();
      await page.click('.book-toggle');
      await page.locator('.remember input').waitFor();
    };
    const resume = async () => {
      await page.getByLabel('合上札记').click();
      await page.click('.socrates .close-btn');
      await page.click('#roundtable-open');
      await panel.locator('.rt-summary').waitFor();
      await panel.locator('.rt-review:enabled').waitFor();
    };
    await visitBook();
    assert.equal(await page.locator('.companion-book li').count(),0);
    await page.locator('.remember input').check();
    await page.locator('.companion-book .book-body:not([inert])').waitFor();
    await resume();
    page.once('dialog',d=>d.accept());
    await flow.first().getByText('记入札记').click();
    await panel.getByText('已记下').waitFor();
    await visitBook();
    await page.locator('.companion-book li').filter({hasText:'圆桌 · 普通人该不该躺平'}).waitFor();
    await resume();
    await panel.locator('.rt-review').click();
    assert.equal(await flow.count(),5);
    await panel.locator('.rt-new').click();
    await panel.locator('[data-seat=nietzsche]').click();
    await panel.locator('.rt-presets button').first().click();
    await panel.locator('.rt-start .rt-primary').click();
    await flow.nth(1).waitFor();
    assert.deepEqual(await seats(),['socrates','marx']);
    await panel.locator('.rt-end').click();
    await comparison(2);
    await panel.locator('.rt-new').click();
    await panel.locator('#rt-topic').fill('这台机器能理解我吗？');
    await panel.locator('.rt-pairings button').nth(1).click();
    assert.equal(await panel.locator('#rt-topic').inputValue(),'这台机器能理解我吗？');
    await panel.locator('.rt-start .rt-primary').click();
    await flow.nth(2).waitFor();
    assert.deepEqual(await seats(),['turing','newton','von-neumann']);
    await panel.locator('.rt-close').click();
    await page.click('#daily-open');
    assert(await page.locator('#daily').isVisible());
    assert.deepEqual(errors,[]);
    console.log('PASS 3/2 seats, interruption, targeting, pause, mobile, refresh, recap, inscription and daily');
  } catch(e){
    await shot('error');
    console.error('panel', (await panel.innerText().catch(()=>'' )).slice(-260), errors);
    throw e;
  } finally { await browser.close(); }
}
test().catch(e=>{console.error(e.message.slice(0,300));process.exitCode=1;});
