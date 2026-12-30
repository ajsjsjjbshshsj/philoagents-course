// Explicit opt-in. Only visit the local metered preview with a new browser profile.
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');

const questions = ['你好，你是谁？', '你觉得什么是爱情？', '什么是正义？'];
const origin = 'http://127.0.0.1:' + Number(process.env.PHASE2_LIVE_PORT || 18963);
const privateText = /【(?:对白|理由|回应|边界)】|reasoning_content|<\/?think>|<(?:calm|questioning|laughing|serious|thinking|surprised)>/;

async function run() {
  assert.equal(process.env.DIALOGUE_LIVE, '1', 'Set DIALOGUE_LIVE=1 to send three local preview turns');
  const browser = await chromium.launch({ channel: 'chrome', args: ['--enable-unsafe-swiftshader'] });
  try {
    const page = await browser.newPage({ viewport: { width: 1320, height: 800 } });
    page.setDefaultTimeout(48000);
    await page.route('**/*', route => route.request().url().startsWith(origin + '/') ? route.continue() : route.abort());
    const turns = [];
    const errors = [];
    page.on('pageerror', error => errors.push(error.name));
    page.on('websocket', socket => {
      let turn;
      socket.on('framesent', ({ payload }) => {
        const { message } = JSON.parse(payload);
        if (!message) return;
        turn = { message, sent: performance.now(), chunks: [] };
        turns.push(turn);
      });
      socket.on('framereceived', ({ payload }) => {
        if (!turn) return;
        const frame = JSON.parse(payload);
        if (privateText.test(payload)) errors.push('private data in websocket');
        if (frame.chunk) {
          turn.first ??= performance.now();
          turn.chunks.push(frame.chunk);
        }
        if (frame.streaming === false) turn.result = frame;
      });
    });

    await page.goto(origin + '/3d.html?quality=low');
    assert.match(await page.innerText('#start-btn'), /真实对话/);
    await page.click('#start-btn');
    await page.click('#choose');
    await page.click('#visitors [data-person="socrates"]');
    const input = page.locator('#philo-chat-input');
    await input.waitFor();
    const sage = page.locator('.sage-line');
    await sage.evaluate(el => {
      window.replyChanges = [];
      new MutationObserver(() => window.replyChanges.push(el.textContent))
        .observe(el, { childList: true, characterData: true, subtree: true });
    });
    for (const [i, question] of questions.entries()) {
      await page.evaluate(() => { window.replyChanges.length = 0; });
      await input.fill(question);
      await page.click('.socrates-send');
      await input.waitFor();
      assert.equal(turns.length, i + 1);
      const { message, result, sent, first, chunks } = turns[i];
      assert.equal(message, question);
      assert.equal(result?.kind, 'saved', result?.reason || 'missing saved response');
      assert.equal(result.turn_index, i + 1);
      assert.equal(chunks.join(''), result.response);
      assert.equal(await sage.textContent(), result.response);
      const changes = await page.evaluate(() => window.replyChanges);
      assert.ok(changes.every(text => !privateText.test(text)));
      const partial = changes.filter(text => text && text !== result.response && result.response.startsWith(text));
      console.log(question, Math.round(first - sent) + 'ms', chunks.length + ' chunks', partial.length + ' partial displays');
      assert.ok(chunks.length > 1 && partial.length > 0, 'expected progressive output for casual dialogue');
    }
    await page.getByText('历史对白', { exact: true }).click();
    await page.locator('.history-line').last().waitFor();
    const history = await page.locator('.history-line').allTextContents();
    const actual = history.slice(-6).map(text => text.slice(text.indexOf('\n') + 1));
    assert.deepEqual(actual, turns.flatMap(turn => [turn.message, turn.result.response]));
    assert.deepEqual(errors, []);
    console.log('Browser output, final replies and history match.');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error.message); process.exitCode = 1; });
