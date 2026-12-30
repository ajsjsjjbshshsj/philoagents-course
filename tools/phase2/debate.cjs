// Offline by default. Only opt in to a metered loopback preview explicitly.
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const path = require('node:path');
const live = process.env.DEBATE_LIVE === '1';
const origin = 'http://127.0.0.1:' + Number(live ? process.env.PHASE2_LIVE_PORT || 18963 : process.env.PHASE2_SANDBOX_PORT || 18962);

async function run() {
  const browser = await chromium.launch({ channel: 'chrome', args: ['--enable-unsafe-swiftshader'] });
  try {
    const page = await browser.newPage({viewport:{width:1320,height:800}});
    page.setDefaultTimeout(48000);
    const errors = [];
    const sends = [];
    const chunks = [];
    let checks = 0;
    page.on('pageerror', err => errors.push(err.message));
    page.on('request', req => { if (req.url().endsWith('/receipt')) checks++; });
    await page.route('**/*', r => r.request().url().startsWith(origin + '/') ? r.continue() : r.abort());
    // The socket loses the saved reply, then the first receipt request goes offline.
    // Reload while the client cannot tell whether the turn was committed.
    if (!live) await page.route('**/receipt', route => route.abort(), {times:1});
    page.on('websocket', ws => {
      ws.on('framesent', frame => {
        const msg = JSON.parse(frame.payload);
        if (msg.message) sends.push(msg);
      });
      ws.on('framereceived', frame => {
        const msg = JSON.parse(frame.payload);
        if (msg.chunk) chunks.push(msg.chunk);
      });
    });
    if (!live) await page.addInitScript(() => {
      window.WebSocket = class extends WebSocket {
        constructor(...args) {
          super(...args);
          this.addEventListener('message', e => {
            if (JSON.parse(e.data).debate?.round === 2) {
              e.stopImmediatePropagation();
              this.close();
            }
          });
        }
      };
    });
    const shot = async name => {
      if (process.env.DEBATE_SCREEN) await page.screenshot({
        path:path.join(process.env.DEBATE_SCREEN, 'debate-' + name + (live ? '-live' : '') + '.png'),
      });
    };
    const input = page.locator('#philo-chat-input');
    const strip = page.locator('.debate-strip');
    const toggle = page.locator('.debate-toggle');
    const panel = page.locator('.debate-panel');
    const enter = async id => {
      await page.click('#choose');
      await page.click('#visitors [data-person="' + id + '"]');
      await input.waitFor();
    };
    const leave = () => page.click('.socrates .close-btn');
    await page.goto(origin + '/3d.html?quality=low');
    assert.match(await page.innerText('#start-btn'), live ? /真实对话/ : /本地模拟回复/);
    await page.click('#start-btn');
    await enter(live ? 'socrates' : 'plato');
    await toggle.click();
    await shot('start');
    await page.click('.debate-action');
    assert.match(await strip.textContent(), /1 \/ 4/);
    assert.equal(sends.length, 0);
    const lines = [
      '我认为人有权躺平，放弃无意义的竞争能让人把力气花在更重要的事上。',
      '我的朋友退出了加班排名，每天按时交活，晚上终于能教女儿骑车了。',
      '我认同不能把责任推给同事。他省掉的是交活后坐在工位上装忙的时间，没人需要替他做事。',
      '只要完成了承诺、没有把负担转嫁给别人，我就有权退出竞争。遇到真正的急事，我仍会留下来帮忙。',
    ];
    for (let i = 0; i < lines.length; i++) {
      await input.fill(lines[i]);
      const started = performance.now();
      await page.click('.socrates-send');
      await input.waitFor();
      if (!live && i === 1) {
        assert.equal(checks, 1);
        assert.equal(await input.getAttribute('data-pending'), '');
        await page.reload();
        await page.click('#start-btn');
        await enter('plato');
        assert.equal(checks, 2);
      }
      const reply = await page.innerText('.sage-line');
      console.log(i + 1, Math.round(performance.now() - started) + 'ms', reply);
      assert.doesNotMatch(reply, /临时提示|无法确认|没有保存|^\s*对[白话][：:]|【对[话白]】|<thinking>|"reply"/);
      if (i === 1) {
        assert.match(reply, /要是|假如|假设|如果|倘若|万一|一旦|若是|换个|\b(if|suppose|imagine)\b/i);
        assert.equal((reply.match(/[？?]/g) || []).length, 1);
      }
      assert.equal(sends[i].debate.previous, i ? sends[i-1].request_id : null);
      assert.equal(sends.length, i + 1);
      if (i < 3) assert.ok((await strip.textContent()).includes((i + 2) + ' / 4'));
      if (i === 1) {
        await shot('counter');
        if (!live) {
          assert.equal(checks, 2);
          await input.fill('这次我想换个角度。');
          await page.reload();
          await page.click('#start-btn');
          await enter('socrates');
          assert.equal(await strip.isVisible(), false);
          await leave();
          await enter('plato');
          assert.match(await strip.textContent(), /3 \/ 4/);
          assert.equal(await input.inputValue(), '这次我想换个角度。');
          assert.equal(sends.length, 2);
        }
      }
    }
    await page.reload();
    await page.click('#start-btn');
    await enter(live ? 'socrates' : 'plato');
    assert.equal(sends.length, 4);
    assert.equal(await toggle.textContent(), '看评议');
    assert.doesNotMatch(chunks.join(''), /"reason"|"counter"|"scope"|"emotion"|<thinking>|【对[白话]】|【理由】|【边界】|【回应】/);
    await toggle.click();
    console.log('Result', await panel.locator('h3').textContent());
    assert.notEqual(await panel.locator('h3').textContent(), '本场未评议');
    if (!live) assert.equal(await panel.locator('h3').textContent(), '本场胜出');
    await shot('verdict');
    const rounds = panel.locator('.debate-replay [data-round]');
    assert.equal(await rounds.count(),4);
    for (let i=0; i<4; i++) {
      await rounds.nth(i).click();
      assert.equal(await panel.locator('.debate-claim').textContent(),'我　'+lines[i]);
    }
    await rounds.nth(2).click();
    await page.click('.debate-share');
    await page.click('.inscription .engrave');
    await page.waitForFunction(() => document.querySelector('.inscription-preview')?.naturalWidth);
    assert.deepEqual(await page.locator('.inscription-preview').evaluate(i=>[i.naturalWidth,i.naturalHeight]), [1080,1440]);
    await shot('card');
    if (process.env.DEBATE_SCREEN) {
      const file = page.waitForEvent('download');
      await page.click('.inscription a[download]');
      await (await file).saveAs(path.join(process.env.DEBATE_SCREEN, live ? 'debate-highlight-live.png' : 'debate-highlight.png'));
    }
    await page.click('.inscription .cancel');
    assert.equal(sends.length,4);
    await page.click('.debate-back');
    assert.equal(await strip.isVisible(),false);
    await page.getByText('历史对白', {exact:true}).click();
    await page.locator('.history-debate').first().waitFor();
    assert.equal(await page.locator('.history-debate').count(), 4);
    const details = page.locator('details.history-debate');
    if (!live) assert.equal(await details.count(), 1);
    if (await details.count()) {
      await details.locator('summary').click();
      const quotes = await details.locator('p').allTextContents();
      assert.ok(quotes.length > 0 && quotes.every(q => lines.some(line => line.includes(q.slice(1,-1)))));
    }
    await page.keyboard.press('Escape');
    await page.click('.inscribe-toggle');
    await page.click('.inscription .engrave');
    await page.waitForFunction(() => document.querySelector('.inscription-preview')?.naturalWidth === 1080);
    await page.click('.inscription .cancel');
    await leave();
    if (!live) {
      await page.click('#daily-open');
      await page.locator('#daily-choices label').first().click();
      await page.locator('#daily-people button').first().click();
      await input.waitFor();
      const draft = await input.inputValue();
      await toggle.click();
      await page.click('.debate-action');
      assert.equal(await page.locator('.debate-lead').textContent(), draft);
      for (const [width,height] of [[844,390],[390,844]]) {
        await page.setViewportSize({width,height});
        await shot('mobile-' + width);
        assert.ok(await page.locator('.socrates-send').evaluate(b => b.getBoundingClientRect().bottom <= innerHeight));
        await toggle.click();
        assert.equal(await panel.isVisible(), true);
        await page.keyboard.press('Escape');
        assert.equal(await panel.isVisible(), false);
      }
      await toggle.click();
      await page.click('.debate-action');
      assert.equal(await strip.isVisible(),false);
      assert.equal(await input.inputValue(), draft);
      await page.click('.socrates-send');
      await input.waitFor();
      assert.equal(sends.length,5);
      assert.equal(sends[4].debate, undefined);
    }
    assert.deepEqual(errors, []);
    console.log('debate checks passed');
  } finally { await browser.close(); }
}
run().catch(err => { console.error(err); process.exitCode = 1; });
