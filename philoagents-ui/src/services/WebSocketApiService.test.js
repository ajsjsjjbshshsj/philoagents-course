import test from 'node:test';
import assert from 'node:assert/strict';
import api from './WebSocketApiService.js';
import { emotions, portraitURL } from '../classes/SocratesPortrait.js';

test('last frame carries text and emotion together, after chunks', async () => {
  globalThis.window = {location: {protocol: 'http:'}};
  globalThis.localStorage = {getItem: () => JSON.stringify({token: 'test', expires_at: 1e11})};
  globalThis.WebSocket = class {
    constructor() { queueMicrotask(() => this.onopen()); }
    send(frame) {
      if (!JSON.parse(frame).message) return;
      queueMicrotask(() => {
        for (const data of [{streaming:true}, {chunk:'好'}, {response:'好', streaming:false, emotion:'serious'}]) {
          this.onmessage({data: JSON.stringify(data)});
        }
      });
    }
    close() {}
  };
  const chunks = [];
  const final = await api.sendMessage({id:'socrates'}, '早', chunk => chunks.push(chunk));
  assert.deepEqual(chunks, ['好']);
  assert.equal(final.emotion, 'serious');
  assert.equal(final.response, '好');
});

test('six portraits and fallback', () => {
  assert.equal(new Set(emotions.map(portraitURL)).size, 6);
  assert.equal(portraitURL('oops'), portraitURL('calm'));
});
