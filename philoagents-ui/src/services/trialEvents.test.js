import test from 'node:test';
import assert from 'node:assert/strict';
import { webcrypto } from 'node:crypto';
import { beginVisit, track, sampleFrame } from './trialEvents.js';

test('no telemetry before opt-in, then one visit, bounded FPS and no conversation text', async t => {
  const sent = [];
  for (const [key, value] of Object.entries({
    crypto: webcrypto,
    localStorage: { getItem: () => JSON.stringify({ token: 'test', expires_at: 1e12 }) },
    window: { PHILOAGENTS_API_URL: 'https://trial.invalid' },
    document: {hidden: false, addEventListener() {}},
    fetch: async (url, opts) => { sent.push(JSON.parse(opts.body)); throw new Error('offline'); }
  })) {
    const old = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, {value, configurable:true});
    t.after(() => old ? Object.defineProperty(globalThis, key, old) : delete globalThis[key]);
  }
  await track('card');
  assert.equal(sent.length, 0);
  beginVisit(true);
  beginVisit(true);
  await track('reply','socrates',127);
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  for (;now<11000;now+=20) sampleFrame(true);
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(sent.map(x=>x.name), ['enter','reply','fps']);
  assert.equal(sent[2].fps, 50);
  assert.equal(new Set(sent.map(x=>x.visit)).size, 1);
  assert.equal(new Set(sent.map(x=>x.event_id)).size, 3);
  assert.deepEqual(Object.keys(sent[1]).sort(), ['device','event_id','first_ms','name','speaker','visit']);
});
