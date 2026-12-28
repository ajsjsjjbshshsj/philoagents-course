// Keep the browser at a fixed size and use the native select, including its
// pointer/keyboard path. Separate UI response from presenting new WebGL frames.
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const origin = 'http://127.0.0.1:' + (Number(process.env.PHILO_SANDBOX_PORT) || 18962);
async function checkScene(page, tier) {
  // Inspect a screenshot after compositor presentation. The WebGL drawing
  // buffer may already have been discarded by the time automation reads it.
  const image = await page.screenshot({clip:{x:640, y:316, width:640, height:440}});
  const { error, lit } = await page.evaluate(async data => {
    const gl = document.querySelector('#scene').getContext('webgl2');
    const bytes = Uint8Array.from(atob(data), char => char.charCodeAt(0));
    const bitmap = await createImageBitmap(new Blob([bytes], {type:'image/png'}));
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 32;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(bitmap, 0, 0, 32, 32);
    bitmap.close();
    const pixels = ctx.getImageData(0, 0, 32, 32).data;
    let lit = 0;
    for (let i = 0; i < pixels.length; i += 4) {
      if (pixels[i] + pixels[i+1] + pixels[i+2] > 45) lit++;
    }
    return {error: gl.getError(), lit};
  }, image.toString('base64'));
  assert.equal(error, 0, tier + ' WebGL error');
  assert(lit > 256, tier + ' scene is blank');
}

async function check() {
  const browser = await chromium.launch({channel:'chrome',
    args:['--enable-unsafe-swiftshader', '--use-angle=swiftshader']});
  try {
    const page = await browser.newPage({viewport:{width:1920,height:1072}});
    page.setDefaultTimeout(45000);
    await page.route('**/*', route => route.request().url().startsWith(origin + '/') ?
      route.continue() : route.abort());
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(origin + '/3d.html');
    assert.match(await page.innerText('#start-btn'), /本地模拟回复/);
    await page.click('#start-btn');
    await page.waitForFunction(() => window.__philo3d?.frames > 3);
    const dropdown = page.locator('#quality');
    const rows = [];
    for (let round = 0; round < 2; round++) {
      for (const tier of ['high','standard','mobile','low','auto']) {
        const expected = tier === 'auto' ? 'low' : tier;
        const t = performance.now();
        await dropdown.click();
        const click = performance.now();
        await page.keyboard.press('Escape');
        await dropdown.selectOption(tier);
        const selected = performance.now();
        const last = await page.evaluate(() => window.__philo3d.frames);
        await page.waitForFunction(({last,expected}) => window.__philo3d.frames > last + 1 &&
          window.__philo3d.quality === expected, {last,expected});
        rows.push([tier, Math.round(click-t), Math.round(selected-click), Math.round(performance.now()-t)]);
        console.log(...rows.at(-1));
        assert.equal(await dropdown.inputValue(), tier);
        await checkScene(page, tier);
      }
    }
    await page.goto(origin + '/3d.html?quality=high');
    await page.click('#start-btn');
    await page.waitForFunction(() => window.__philo3d.frames > 4);
    await checkScene(page, 'direct high');
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
}
check().catch(e => { console.error(e); process.exitCode = 1; });
