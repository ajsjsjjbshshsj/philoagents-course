// Run against sandbox.py only. Everything including auth and WS stays on loopback.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const url = 'http://127.0.0.1:18962';
async function main() {
  const browser = await chromium.launch({ channel: 'chrome', args: ['--enable-unsafe-swiftshader'] });
  try {
    const page = await browser.newPage({ viewport: { width: 860, height: 480 } });
    page.setDefaultTimeout(40000);
    await page.route('**/*', (route) =>
      route
        .request()
        .url()
        .startsWith(url + '/')
        ? route.continue()
        : route.abort(),
    );

    const events = [];
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('response', (r) => {
      if (r.url() === url + '/events') {
        const name = r.request().postDataJSON().name;
        events.push([name, r.status()]);
        console.log(name, r.status());
      }
    });
    await page.addInitScript(() => {
      Object.defineProperties(navigator, {
        canShare: { value: () => true },
        share: {
          value: async ({ files }) => {
            if (files[0]?.type !== 'image/png') throw Error('Expected PNG');
          },
        },
      });
    });
    await page.goto(url + '/3d.html');
    assert.match(await page.locator('#start-btn').innerText(), /本地模拟回复/, 'Use sandbox.py only');
    const choice = page.locator('#start-card input[type=checkbox]');
    await choice.waitFor();
    assert.equal(await choice.isChecked(), false);
    await page.click('#start-btn');
    await page.waitForTimeout(500);
    assert.equal(events.length, 0);
    await page.reload();
    await page.evaluate(() =>
      localStorage.setItem('philoagents_session', JSON.stringify({ token: 'stale', expires_at: 1e12 })),
    );
    await choice.check();
    await page.click('#start-btn');
    await page.click('#approach');
    const input = page.locator('#philo-chat-input');
    await input.waitFor();
    await input.fill('我认为自由就是能选择自己的道路。');
    await input.press('Enter');
    await page.waitForFunction(() =>
      document.querySelector('.sage-line')?.textContent.includes('同样的选择'),
    );
    await input.waitFor();
    await page.waitForTimeout(500);
    for (const name of ['enter', 'opened', 'reply'])
      assert(
        events.some(([k, status]) => name === k && status === 204),
        name,
      );
    assert.deepEqual(
      events.filter((e) => e[0] === 'enter').map((e) => e[1]),
      [401, 204],
    );
    console.log('verified opt-in, renewal and first reply');
    const book = page.locator('.companion-book');
    await page.click('.book-toggle');
    await book.getByText(/陌生人 · 2/).waitFor();
    await book.locator('.remember input').check();
    await book.locator('textarea').fill('我准备跨专业考研');
    await book.locator('button[type=submit]').click();
    await book.getByText('我准备跨专业考研', { exact: true }).waitFor();
    await book.getByText('修改', { exact: true }).click();
    await book.locator('textarea').fill('我改为准备找工作');
    await book.locator('button[type=submit]').click();
    await book.getByText('我改为准备找工作', { exact: true }).waitFor();
    await book.locator('header button').click();
    await page.click('.socrates .close-btn');
    await page.keyboard.press('Space');
    await input.waitFor();
    await page.click('.book-toggle');
    await book.getByText('我改为准备找工作', { exact: true }).waitFor();
    await book.getByText(/陌生人 · 2/).waitFor();
    console.log('verified +2 opinion and persistence');
    await book.locator('.remember input').uncheck();
    await book.locator('textarea').waitFor({ state: 'hidden' });
    await book.getByText('删除', { exact: true }).click();
    await book.locator('li').waitFor({ state: 'detached' });
    await book.locator('header button').click();
    console.log('verified note create/edit/reopen/disable/delete');
    async function talk(text) {
      await input.fill(text);
      await input.press('Enter');
      await page.getByText(text, { exact: true }).first().waitFor();
      await input.waitFor();
    }
    await talk('我也愿意承担相应的后果。');
    const ribbon = page.locator('.question-ribbon');
    assert.equal(await ribbon.isVisible(), false);
    await talk('但别人的看法总让我犹豫。');
    await ribbon.click();
    const question = book.locator('.unfinished');
    await question.getByRole('button', { name: '留到明天' }).click();
    await question.getByText('接着聊').waitFor();
    await book.locator('header button').click();
    await page.click('.socrates .close-btn');
    await page.keyboard.press('Space');
    await input.waitFor();
    await ribbon.waitFor();
    assert.equal(await ribbon.innerText(), '未完的一问');
    await page.setViewportSize({ width: 1280, height: 800 });
    await ribbon.click();
    if (process.env.PHASE2_SCREEN) await page.screenshot({ path: process.env.PHASE2_SCREEN });
    await question.getByText('接着聊').click();
    const prefix = await input.inputValue();
    assert.match(prefix, /^关于「假如无人/);
    await talk(prefix + '我想我会选择另一条路。');
    await ribbon.waitFor({ state: 'hidden' });
    console.log('verified question offer, opt-in, reopen, explicit reply and removal');
    for (const idea of [
      '选择有代价',
      '失去机会也是真实的',
      '有些门一旦关上就不会再开',
      '还需要顾及家人',
      '我的朋友也会受到影响',
      '有人在替我承担风险',
    ]) {
      await talk('我不同意，因为' + idea + '，我不能只考虑今天。');
    }
    const seal = page.locator('.companion-title button').first();
    await page.getByText('Ⅱ · 相识', { exact: true }).waitFor();
    await seal.click();
    await book.getByText('你有没有为坚持自己的看法，付出过什么代价？').click();
    assert.match(await input.inputValue(), /付出过什么代价/);
    // Each event is independent. The mock share may resolve before the click is acknowledged.
    const saved = ['card', 'save_click', 'share_click', 'share_resolved'].map((name) =>
      page.waitForResponse((r) => r.url() === url + '/events' && r.request().postDataJSON().name === name),
    );
    await page.click('.inscribe-toggle');
    await page.click('.inscription .engrave');
    const [download] = await Promise.all([page.waitForEvent('download'), page.click('.inscription a')]);
    assert.equal(await download.failure(), null);
    const size = await page
      .locator('.inscription-preview')
      .evaluate((el) => [el.naturalWidth, el.naturalHeight]);
    assert.deepEqual(size, [1080, 1440]);
    await Promise.all([
      ...saved,
      page.getByRole('button', { name: '分享图片' }).click(),
    ]);
    for (const name of ['card', 'save_click', 'share_click', 'share_resolved']) {
      assert(
        events.some(([k, s]) => k === name && s === 204),
        name,
      );
    }
    assert.equal(events.filter(([k, s]) => k === 'reply' && s === 204).length, 10);
    assert.deepEqual(errors, []);
    console.log('verified ten replies, level unlock, PNG download, mocked share and events');
    const { token, key } = await page.evaluate(() => ({
      token: JSON.parse(localStorage.getItem('philoagents_session')).token,
      key: localStorage.getItem('philoagents_notebook_v1'),
    }));
    const headers = { Authorization: 'Bearer ' + token };
    const data = { companion_key: key };
    const address = url + '/companions/plato';
    assert.equal((await page.request.post(address, { data })).status(), 401);
    const res = await page.request.post(url + '/chat', {
      headers,
      data: { ...data, philosopher_id: 'plato', message: '今天的风很温柔。' },
    });
    assert.equal(res.status(), 200);
    assert.equal((await res.json()).companion.rapport.points, 1);
    const other = await page.request.post(address, { headers, data });
    assert.equal((await other.json()).rapport.points, 1);
    console.log('verified HTTP auth, fallback response and isolation');
  } finally {
    await browser.close();
  }
}
main().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
