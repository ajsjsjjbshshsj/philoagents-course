// Local simulated replies only. Exercise every portrait through the actual directory.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const url = 'http://127.0.0.1:' + (Number(process.env.PHILO_SANDBOX_PORT) || 18962);

async function run() {
  const browser = await chromium.launch({channel:'chrome', args:['--enable-unsafe-swiftshader']});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:720}});
    const errors = [];
    const portraits = [];
    page.on('pageerror', e => errors.push(e.message));
    let delay = false;
    await page.route('**/*', async route => {
      const path = route.request().url();
      if (path.includes('/socrates-calm.')) portraits.push(path.split('/').pop());
      if (!path.startsWith(url + '/') || /\/plato-calm\.(jpg|webp)$/.test(path)) return route.abort();
      if (delay && path.includes('/chat-history/')) await new Promise(r => setTimeout(r, 800));
      // Local sandbox has no knowledge index. Supply a synthetic reference
      // only for the history component and keep all server turns unchanged.
      if (path.includes('/chat-history/socrates?') && !delay) {
        const response = await route.fetch();
        const body = await response.json();
        for (const turn of body.turns) {
          if (turn.kind === 'dialogue') {
            turn.sources = [{reference:'Example <b>section</b>', url:'javascript:alert(1)'}];
          }
        }
        return route.fulfill({response, json:body});
      }
      return route.continue();
    });
    await page.goto(url + '/3d.html');
    assert.match(await page.innerText('#start-btn'), /本地模拟回复/);
    await page.click('#start-btn');
    const people = await page.locator('#visitors button').evaluateAll(buttons =>
      buttons.map(b => [b.dataset.person, b.textContent]));
    assert.equal(people.length, 12);
    const input = page.locator('#philo-chat-input');
    const history = page.locator('.history-panel');
    const send = page.locator('.socrates-send');
    const book = page.locator('.companion-book');
    for (const [id, name] of people) {
      await page.click('#choose');
      assert.equal(await page.evaluate(() => window.__philo3d.rendering), false);
      await page.click('#visitors button[data-person="' + id + '"]');
      await input.waitFor();
      assert.equal(await page.evaluate(() => window.__philo3d.activeId), id);
      assert.equal(await page.evaluate(() => window.__philo3d.rendering), false);
      assert((await page.innerText('.socrates-talk header span')).includes(name));
      await page.waitForFunction(() => document.querySelector('.socrates-art img.active')?.naturalWidth > 0);
      if (id === 'plato') assert(await page.evaluate(() => window.__philo3d.portraitOf('plato').failed));
      if (id === 'socrates') assert.deepEqual(portraits, ['socrates-calm.webp']);
      if (id === 'confucius' || id === 'socrates') {
        for (const [width, height] of [[390,844], [844,390], [1280,720]]) {
          await page.setViewportSize({width,height});
          await page.getByText('历史对白', {exact:true}).click();
          await history.locator('.history-line').first().waitFor();
          await send.click({trial:true, timeout:3000});
          await input.focus();
          await page.keyboard.press('Escape');
          assert.equal(await history.isVisible(), false);
          assert(await input.isVisible());
        }
        delay = true;
        await page.getByText('历史对白', {exact:true}).click();
        await history.getByText(/正在读取/).waitFor();
        await page.keyboard.press('Escape');
        delay = false;
        assert.equal(await history.locator('.history-messages').textContent(), '');
        await page.click('.book-toggle');
        await book.waitFor();
        await page.keyboard.press('Escape');
        assert.equal(await book.isVisible(), false);
        assert(await input.isVisible());
      }
      const question = id === 'von-neumann' ? '零和博弈一定要用混合策略吗？' : name + '，我认为勇气需要练习。';
      await input.fill(question);
      await send.click();
      await page.locator('.inscribe-toggle').waitFor();
      assert.match(await page.innerText('.sage-line'), /同样的选择/);
      await page.getByText('历史对白', {exact:true}).click();
      await history.getByText(question, {exact:false}).waitFor();
      assert.equal(await history.locator('select').inputValue(), id);
      if (id === 'socrates') {
        await page.click('.history-sources summary');
        assert.equal(await page.innerText('.history-sources p'), 'Example <b>section</b>');
        assert.equal(await history.locator('.history-sources a, .history-sources b').count(), 0);
        assert(await send.isVisible());
      } else if (id === 'von-neumann') {
        await page.click('.history-sources summary');
        assert.match(await history.innerText('.reading-guide'), /编者导读.*鞍点.*纯策略/);
        const source = history.locator('.history-sources a');
        assert.equal(await source.getAttribute('rel'), 'noopener noreferrer');
        assert.match(await source.getAttribute('href'), /^https:\/\/gtl\.csa\.iisc\.ac\.in\//);
        assert(await send.isVisible());
      } else assert.equal(await history.locator('.history-sources').count(), 0);
      await page.keyboard.press('Escape');
      await page.click('.socrates .close-btn');
      await page.waitForFunction(() => window.__philo3d.rendering);
      const distance = await page.evaluate(id => {
        const [x,z] = window.__philo3d.playerPos;
        const [px,,pz] = window.__philo3d.portraitOf(id).position;
        return Math.hypot(px-x,pz-z);
      }, id);
      console.log(id, 'exit distance', distance.toFixed(2));
      assert(distance > 2.6, id);
    }
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
}
run().catch(e => { console.error(e); process.exitCode = 1; });
