// Offline by default. Real calls require an explicit opt-in and a loopback preview.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const path = require('node:path');
const live = process.env.DAILY_LIVE === '1';
const origin = 'http://127.0.0.1:' + Number(live ? process.env.PHASE2_LIVE_PORT || 18963 : process.env.PHASE2_SANDBOX_PORT || 18962);

async function run() {
  const browser = await chromium.launch({ channel: 'chrome', args: ['--enable-unsafe-swiftshader'] });
  try {
    const page = await browser.newPage({ viewport: { width: 1320, height: 800 } });
    const errors = [];
    let streams = 0;
    let openings = 0;
    page.on('pageerror', error => errors.push(error.message));
    page.on('websocket', () => streams++);
    page.on('request', req => { if (req.url().endsWith('/opening')) openings++; });
    await page.route('**/*', route => route.request().url().startsWith(origin + '/') ? route.continue() : route.abort());
    await page.goto(origin + '/3d.html?quality=low');
    assert.match(await page.innerText('#start-btn'), live ? /真实对话/ : /本地模拟回复/);
    await page.click('#start-btn');
    const board = page.locator('#daily');
    const guests = board.locator('#daily-people button');
    const positions = board.locator('label');
    const input = page.locator('#philo-chat-input');
    const close = () => page.click('.socrates .close-btn');
    const open = () => page.click('#daily-open');
    const refresh = async () => {
      await page.reload();
      await page.click('#start-btn');
    };
    const screenshot = async name => {
      if (process.env.DAILY_SCREEN) {
        await page.screenshot({ path: path.join(process.env.DAILY_SCREEN, name + (live ? '-live' : '') + '.png') });
      }
    };
    await open();
    assert.equal(await guests.count(), 3);
    assert.equal(await guests.first().isDisabled(), true);
    const people = new Set();
    for (let i = 0; i < 4; i++) {
      for (const id of await guests.evaluateAll(els => els.map(el=>el.dataset.guest))) people.add(id);
      await page.click('#daily-next');
    }
    assert.equal(people.size, 12);
    assert.equal(await page.evaluate(() => window.__philo3d.rendering), false);
    await positions.nth(1).click();
    const stance = await positions.nth(1).textContent();
    await page.waitForFunction(() => [...document.querySelectorAll('#daily img')].every(i => i.naturalWidth));
    await screenshot('daily-desktop');
    for (const [width, height, name] of [[844, 390, 'landscape'], [390, 844, 'portrait']]) {
      await page.setViewportSize({ width, height });
      await screenshot('daily-' + name);
      assert.ok(await board.evaluate(d => d.scrollWidth <= d.clientWidth + 1));
      assert.ok(await guests.last().evaluate(b => b.getBoundingClientRect().bottom < innerHeight));
    }
    await page.setViewportSize({ width: 1320, height: 800 });
    await page.keyboard.press('Escape');
    await board.waitFor({ state: 'hidden' });
    await open();
    const first = await guests.first().getAttribute('data-guest');
    // Cancel the walk. A fresh visit through the old directory must be ordinary chat.
    await guests.first().click();
    await page.keyboard.down('w');
    await page.waitForTimeout(550);
    await page.keyboard.up('w');
    await page.click('#choose');
    await page.click('#visitors [data-person="' + first + '"]');
    await input.waitFor();
    assert.equal(await input.inputValue(), '');
    assert.equal(await page.locator('.socrates-choices button').count() > 0, true);
    const oldDraft = '我想先想想再说。';
    await input.fill(oldDraft);
    await close();
    await open();
    await guests.first().click();
    await page.click('#daily-hint button');
    await input.waitFor();
    assert.equal(await input.inputValue(), oldDraft);
    await input.fill('');
    await close();
    console.log('checked desktop, landscape, portrait, cancelled walk, preserved draft');
    const priorOpenings = openings;
    for (const i of [0, 1]) {
      await open();
      const guest = await guests.nth(i).getAttribute('data-guest');
      await guests.nth(i).click();
      await input.waitFor();
      assert.equal(await page.evaluate(() => window.__philo3d.activeId), guest);
      const draft = await input.inputValue();
      assert.ok(draft.includes(stance));
      assert.equal(await page.locator('.sage-line').textContent(), draft);
      assert.equal(await page.locator('.inscribe-toggle').isVisible(), false);
      assert.equal(openings, priorOpenings);
      assert.equal(streams, i);
      if (!i) {
        await input.fill(draft + '我怕自己慢慢习惯。');
        assert.equal(await page.locator('.sage-line').textContent(), await input.inputValue());
        await refresh();
        await open();
        await guests.first().click();
        await page.click('#daily-hint button');
        await input.waitFor();
        assert.equal(await input.inputValue(), draft + '我怕自己慢慢习惯。');
        assert.equal(await page.locator('.sage-line').textContent(), await input.inputValue());
        assert.equal(openings, priorOpenings);
        assert.equal(streams, 0);
        await screenshot('daily-draft');
      }
      await page.click('.socrates-send');
      await page.locator('.inscribe-toggle').waitFor();
      await input.waitFor();
      assert.equal(streams, i + 1);
      if (!i) {
        await page.click('.inscribe-toggle');
        await page.click('.inscription .engrave');
        await page.waitForFunction(() => document.querySelector('.inscription-preview')?.naturalWidth);
        assert.deepEqual(await page.locator('.inscription-preview').evaluate(i => [i.naturalWidth, i.naturalHeight]), [1080,1440]);
        await page.click('.inscription .cancel');
      }
      await close();
    }
    await refresh();
    await open();
    assert.equal(await board.locator(':checked').count(), 1);
    assert.equal(streams, 2);
    await page.click('#daily-review summary');
    const articles = board.locator('article');
    assert.equal(await articles.count(), 2);
    assert.match(await articles.first().textContent(), /我怕自己慢慢习惯/);
    assert.doesNotMatch(await articles.last().textContent(), /我怕自己慢慢习惯/);
    const opinions = await articles.evaluateAll(cards => cards.map(card =>
      [...card.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('')
    ));
    assert.ok(opinions.every(t => t.trim() && !/临时提示|【对白】|reasoning_content|<thinking>/.test(t)));
    assert.notEqual(opinions[0], opinions[1]);
    if (live) console.log('Daily replies', opinions);
    await screenshot('daily-compare');
    await articles.last().getByText('立场卡', {exact:true}).click();
    await page.click('.inscription .engrave');
    await page.waitForFunction(() => document.querySelector('.inscription-preview')?.naturalWidth);
    assert.deepEqual(await page.locator('.inscription-preview').evaluate(i=>[i.naturalWidth,i.naturalHeight]), [1080,1440]);
    await screenshot('daily-card');
    if (process.env.DAILY_SCREEN) {
      const file = page.waitForEvent('download');
      await page.click('.inscription a[download]');
      await (await file).saveAs(path.join(process.env.DAILY_SCREEN, live ? 'daily-stance-live.png' : 'daily-stance.png'));
    }
    await page.click('.inscription .cancel');
    await positions.first().click();
    assert.equal(await board.locator('details').isVisible(), false);
    await positions.nth(1).click();
    assert.equal(await articles.count(), 2);
    await page.click('#daily-review summary');
    await articles.last().getByText('用这句辩一场', {exact:true}).click();
    await input.waitFor();
    assert.ok((await input.inputValue()).includes(stance));
    assert.match(await page.innerText('.debate-strip'), /1 \/ 4/);
    assert.equal(streams, 2);
    await page.click('.debate-toggle');
    await page.click('.debate-action');
    await input.fill('');
    await close();
    await page.click('#choose');
    await page.click('#visitors [data-person="' + first + '"]');
    await input.waitFor();
    assert.equal(await input.inputValue(), '');
    assert.match(await page.locator('.player-line').textContent(), /我怕自己慢慢习惯/);
    await close();
    const titles = new Set();
    const tomorrow = Date.now() + 86400000;
    for (let i = 0; i < 14; i++) {
      await page.clock.setFixedTime(new Date(tomorrow + 86400000 * i));
      await open();
      titles.add(await page.innerText('#daily-title'));
      assert.equal(await board.locator(':checked').count(), 0);
      assert.equal(await articles.count(), 0);
      assert.equal(await guests.count(), 3);
      await page.click('#daily-close');
    }
    assert.equal(titles.size, 14);
    assert.deepEqual(errors, []);
    console.log('checked explicit send, isolated answers, 1080x1440 inscription, saved history, free chat and 14 dates');
  } finally {
    await browser.close();
  }
}
run().catch(e => { console.error(e); process.exitCode = 1; });
