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
      if (/socrates-calm\.webp|socrates-questioning\.(webp|png)|layers\/veil.png/.test(path)) return route.abort();
      return route.continue();
    });
    await page.addInitScript(() => {
      window.sent = 0;
      Object.defineProperty(navigator, 'hardwareConcurrency', {value:8});
      Object.defineProperty(navigator, 'deviceMemory', {value:8});
      // Exercise the automatic path even if CI uses software WebGL.
      const proto = WebGL2RenderingContext.prototype;
      const getExtension = proto.getExtension;
      proto.getExtension = function (name) {
        return name === 'WEBGL_debug_renderer_info' ? null : getExtension.call(this, name);
      };
      const request = requestAnimationFrame.bind(window);
      let offset = 0;
      window.requestAnimationFrame = callback => request(t => {
        if (window.slow) offset += 180;
        callback(t + offset);
      });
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
            if (window.drop === 'fallback') {
              this.dispatchEvent(new MessageEvent('message', {data:JSON.stringify({
                kind:'fallback', response:'', notice:'请稍后再问。', streaming:false,
              })}));
              return;
            }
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
    assert(!loads.some(path => /socrates-(surprised|thinking|questioning)\./.test(path)));
    for (const tier of ['high','standard','mobile','low']) {
      await page.selectOption('#quality', tier);
      const frame = await page.evaluate(() => window.__philo3d.frames);
      await page.waitForFunction(n => window.__philo3d.frames > n + 1, frame);
      assert.equal(await page.evaluate(() => window.__philo3d.quality), tier);
    }
    await page.selectOption('#quality', 'auto');
    await page.evaluate(() => { window.slow = true; });
    await page.waitForFunction(() => window.__philo3d.quality === 'low');
    await page.evaluate(() => { window.slow = false; });
    assert.equal(await page.inputValue('#quality'), 'auto');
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
    await page.waitForFunction(() => document.querySelector('.socrates-art img[data-emotion="questioning"]').hidden);
    assert(loads.some(path => path.includes('socrates-questioning.png')));
    assert(!loads.some(path => /socrates-(surprised|thinking)\./.test(path)));
    assert.equal(await page.locator('.socrates-art img.active').getAttribute('data-emotion'), 'calm');
    assert.deepEqual(loads.filter(path => path.includes('/socrates-calm.')).map(path => path.split('/').pop()),
      ['socrates-calm.webp', 'socrates-calm.png']);
    const text = '我认为勇气来自愿意面对自己的错误。';
    await input.focus();
    await input.dispatchEvent('compositionstart');
    await input.fill('勇气');
    await input.press('Enter');
    await input.evaluate(field => {
      field.dispatchEvent(new CompositionEvent('compositionend', {data: '勇气'}));
      field.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
    });
    assert.equal(await input.inputValue(), '勇气');
    assert.equal(await page.evaluate(() => window.sent), 0);
    // Emulate the panned, reduced visual viewport while the layout viewport
    // remains full height. This does not exercise an actual mobile IME.
    const fits = await page.evaluate(() => {
      const viewport = window.visualViewport;
      try {
        Object.defineProperty(viewport, 'height', {value:160, configurable:true});
        Object.defineProperty(viewport, 'offsetTop', {value:48, configurable:true});
        viewport.dispatchEvent(new Event('resize'));
        viewport.dispatchEvent(new Event('scroll'));
        return ['#philo-chat-input', '.socrates-send', '.sage-line'].every(selector => {
          const element = document.querySelector(selector);
          const rect = element.getBoundingClientRect();
          return rect.top >= 48 && rect.bottom <= 208 && rect.height > 0 &&
            document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2) === element;
        });
      } finally {
        delete viewport.height;
        delete viewport.offsetTop;
        viewport.dispatchEvent(new Event('resize'));
      }
    });
    assert(fits);
    assert.equal(await input.inputValue(), '勇气');
    assert.equal(await page.locator('.keyboard-open').count(), 0);
    await page.waitForTimeout(120);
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
    async function visit(id) {
      await page.click('#choose');
      await page.click('#visitors button[data-person="' + id + '"]');
      await input.waitFor();
      assert.equal(await page.evaluate(() => window.__philo3d.activeId), id);
    }
    await send('outbound');
    await page.getByText(/这句话没有保存/).waitFor();
    assert.equal(await input.inputValue(), text);
    assert.equal(await input.isEditable(), true);
    const unsent = '未保存以后编辑的草稿。';
    await input.fill(unsent);
    await page.keyboard.press('Escape');
    await visit('plato');
    assert.equal(await input.inputValue(), '');
    await page.click('.socrates .close-btn');
    await visit('socrates');
    assert.equal(await input.inputValue(), unsent);
    assert.match(await sage.innerText(), /这句话没有保存/);
    assert.equal(await page.locator('.socrates-send').innerText(), '发送');
    assert.equal(receipts.length, 2);
    assert.equal(await page.evaluate(() => window.sent), 2);
    offline = true;
    await send('outbound');
    await page.getByText(/暂时无法确认是否保存/).waitFor();
    assert.equal(await input.inputValue(), text);
    assert.equal(await input.isEditable(), true);
    const revised = '我想改问勇气和诚实的关系。';
    await input.fill(revised);
    await page.keyboard.press('Escape');
    await visit('plato');
    assert.equal(await input.inputValue(), '');
    assert(!(await sage.innerText()).includes('确认是否保存'));
    await page.click('.socrates .close-btn');
    await visit('socrates');
    assert.equal(await input.inputValue(), revised);
    offline = false;
    await page.getByRole('button', {name:'再确认', exact:true}).click();
    await page.getByText(/这句话没有保存/).waitFor();
    assert.equal(receipts.length, 5);
    assert.equal(receipts[2], receipts[3]);
    assert.equal(receipts[2], receipts[4]);
    assert.equal(await input.inputValue(), revised);
    assert.equal(await page.evaluate(() => window.sent), 3);
    await send('fallback');
    await page.getByText(/临时提示/).waitFor();
    assert.equal(await input.inputValue(), text);
    assert.equal(await page.locator('.inscribe-toggle').isVisible(), false);
    assert(await sage.isDisabled());
    const box = await sage.boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    assert.equal(await page.locator('.inscription').isVisible(), false);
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
