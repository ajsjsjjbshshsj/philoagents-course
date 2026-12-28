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

test('renew rejected visit once, keeping the same event ID', async t => {
  const { beginVisit } = await import('./trialEvents.js?expired');
  const store = new Map([['philoagents_session',JSON.stringify({ token:'stale', expires_at:1e12 })]]);
  const sent=[];
  let renewed=0;
  for (const [key, value] of Object.entries({
    crypto: webcrypto, window:{PHILOAGENTS_API_URL:'https://trial.invalid'},
    document:{addEventListener(){}},
    localStorage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)},
    fetch:async(url,opts)=>{
      if (url.endsWith('/session')) {
        renewed++;
        return {ok:true,json: async()=>({token:'new',expires_at:1e12})};
      }
      sent.push([opts.headers.Authorization,opts.body]);
      return {status:401};
    }
  })) {
    const old=Object.getOwnPropertyDescriptor(globalThis,key);
    Object.defineProperty(globalThis,key,{value,configurable:true});
    t.after(()=>old?Object.defineProperty(globalThis,key,old):delete globalThis[key]);
  }
  beginVisit(false);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(renewed,1);
  assert.deepEqual(sent.map(s=>s[0]),['Bearer stale','Bearer new']);
  assert.equal(sent[0][1],sent[1][1]);
});
