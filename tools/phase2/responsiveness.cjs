// Measure browser actions end to end, including Playwright actionability checks.
// No DOM click shortcuts, model requests or external services.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const url = 'http://127.0.0.1:' + (Number(process.env.PHILO_SANDBOX_PORT) || 18962);

async function run() {
  const browser = await chromium.launch({channel:'chrome',
    args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader']});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:720}});
    await page.route('**/*', r => r.request().url().startsWith(url + '/') ? r.continue() : r.abort());
    page.setDefaultTimeout(45000);
    await page.goto(url + '/3d.html');
    assert.match(await page.innerText('#start-btn'), /本地模拟回复/);
    const timings = {};
    async function time(name, fn) {
      const start = performance.now();
      await fn();
      (timings[name] ??= []).push(Math.round(performance.now() - start));
    }
    await time('start', () => page.click('#start-btn'));
    const tier = await page.evaluate(() => window.__philo3d.quality);
    await time('approach', () => page.click('#approach'));
    const input = page.locator('#philo-chat-input');
    await time('walk', () => input.waitFor());
    const frames = () => page.evaluate(() => window.__philo3d.frames);
    const before = await frames();
    for (let i = 0; i < 3; i++) {
      await time('focus', () => input.click());
      await time('type', () => page.keyboard.insertText('勇敢' + i));
      await time('open', () => page.click('.book-toggle'));
      await time('close', () => page.click('.companion-book header button'));
    }
    assert.equal(await input.inputValue(), '勇敢0勇敢1勇敢2');
    const draws = await frames() - before;
    console.log(JSON.stringify({tier, timings, draws}));
    assert.equal(tier, 'low');
    assert.equal(draws, 0);
  } finally { await browser.close(); }
}
run().catch(e => { console.error(e); process.exitCode = 1; });
