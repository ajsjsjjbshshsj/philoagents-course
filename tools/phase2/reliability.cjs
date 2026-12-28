// Use the offline sandbox only. Drop selected frames inside this browser, never on the server.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const url = 'http://127.0.0.1:' + (Number(process.env.PHILO_SANDBOX_PORT) || 18962);

async function test() {
  const browser = await chromium.launch({ channel: 'chrome', args: ['--enable-unsafe-swiftshader'] });
  try {
    const page = await browser.newPage({viewport: {width: 920, height: 540}});
    const errors = [], receipts = [], loads = [];
    page.setDefaultTimeout(30000);
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', msg => {
      if (msg.type() === 'error' && msg.text().includes('THREE.WebGLProgram')) errors.push(msg.text());
    });
    let offline = false;
    await page.route('**/*', route => {
      const path = route.request().url();
      if (!path.startsWith(url + '/')) return route.abort();
      if (path.endsWith('/receipt')) {
        receipts.push(route.request().postDataJSON().request_id);
        if (offline) return route.abort();
      }
      loads.push(path);
      if (/socrates-surprised.png|layers\/veil.png/.test(path)) return route.abort();
      return route.continue();
    });
    await page.addInitScript(() => {
      window.sent = 0;
      window.WebSocket = class extends WebSocket {
        constructor(...args) {
          super(...args);
          this.addEventListener('message', e => {
            const data = JSON.parse(e.data);
            if (window.drop === 'final' && data.streaming === false) {
              e.stopImmediatePropagation();
              this.close();
            }
          });
        }
        send(frame) {
          if (JSON.parse(frame).message) {
            window.sent++;
            if (window.drop === 'outbound') return this.close();
          }
          return super.send(frame);
        }
      };
    });
    await page.goto(url + '/3d.html?quality=low');
    assert.match(await page.innerText('#start-btn'), /本地模拟回复/);
    await page.click('#start-btn');
    await page.waitForFunction(() => window.__philo3d?.portrait.emotion === 'calm');
    assert.equal(await page.evaluate(() => window.__philo3d.portrait.flat), true);
    assert(!loads.some(path => path.includes('socrates-surprised.png')));
    for (const tier of ['high','standard','mobile','low']) {
      await page.selectOption('#quality', tier);
      const frame = await page.evaluate(() => window.__philo3d.frames);
      await page.waitForFunction(n => window.__philo3d.frames > n + 1, frame);
      assert.equal(await page.evaluate(() => window.__philo3d.quality), tier);
    }
    const paused = await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', {value:true, configurable:true});
      document.dispatchEvent(new Event('visibilitychange'));
      return window.__philo3d.frames;
    });
    await page.waitForTimeout(250);
    assert.equal(await page.evaluate(() => window.__philo3d.frames), paused);
    await page.evaluate(() => {
      delete document.hidden;
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.waitForFunction(n => window.__philo3d.frames > n, paused);
    await page.evaluate(() => {
      window.loss = document.querySelector('#scene').getContext('webgl2').getExtension('WEBGL_lose_context');
      window.loss.loseContext();
    });
    await page.waitForFunction(() => !window.__philo3d.rendering);
    await page.waitForTimeout(300);
    await page.evaluate(() => window.loss.restoreContext());
    await page.waitForFunction(() => window.__philo3d.rendering);
    console.log('quality, simulated visibility, WebGL loss and restoration passed');
    await page.click('#approach');
    const input = page.locator('#philo-chat-input');
    await input.waitFor();
    assert(loads.some(path => path.includes('socrates-surprised.png')));
    const text = '我认为勇气来自愿意面对自己的错误。';
    async function send(drop) {
      await page.evaluate(mode => { window.drop = mode; }, drop);
      await input.fill(text);
      await input.press('Enter');
    }
    const sage = page.locator('.sage-line');
    await send('final');
    await page.waitForFunction(() => !document.querySelector('.inscribe-toggle').hidden);
    assert.match(await sage.innerText(), /同样的选择/);
    assert.equal(await input.inputValue(), '');
    assert.equal(receipts.length, 1);
    await page.click('.book-toggle');
    await page.locator('.companion-book').getByText(/陌生人 · 2/).waitFor();
    await page.click('.companion-book header button');
    await send('outbound');
    await page.getByText(/这句话没有保存/).waitFor();
    assert.equal(await input.inputValue(), text);
    assert.equal(await input.isEditable(), true);
    offline = true;
    await send('outbound');
    await page.getByText(/暂时无法确认是否保存/).waitFor();
    assert.equal(await input.inputValue(), text);
    assert.equal(await input.isEditable(), false);
    offline = false;
    await page.getByRole('button', {name:'再确认', exact:true}).click();
    await page.getByText(/这句话没有保存/).waitFor();
    assert.equal(receipts[2], receipts[3]);
    assert.equal(await page.evaluate(() => window.sent), 3);
    const count = await page.evaluate(async () => {
      const {token} = JSON.parse(localStorage.getItem('philoagents_session'));
      const history = await fetch('/chat-history/socrates', {headers:{Authorization:'Bearer ' + token}});
      return (await history.json()).turns.filter(t => t.kind === 'dialogue').length;
    });
    assert.equal(count, 1);
    assert.deepEqual(errors, []);
    console.log('missing texture, lost final, no delivery, offline check, manual recovery and single history passed');
  } finally {
    await browser.close();
  }
}
test().catch(e => { console.error(e); process.exitCode = 1; });
