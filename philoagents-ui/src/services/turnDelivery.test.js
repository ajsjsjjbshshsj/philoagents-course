import test from 'node:test';
import assert from 'node:assert/strict';
import socket from './WebSocketApiService.js';
import api from './ApiService.js';
import { classify, deliver } from './turnDelivery.js';

const turn = { npc: { id: 'socrates' }, message: '勇气是什么？', request: 'same-id' };

test('buffered source turn uses one HTTP send and recovers only by original receipt', async t => {
  const ws = t.mock.method(socket, 'sendMessage', () => assert.fail());
  const post = t.mock.method(api, 'sendMessage', async () => { throw new Error('lost'); });
  t.mock.method(api, 'receipt', async (id, request) => {
    assert.equal(request, turn.request);
    return {kind: 'saved', response: '已保存', timing: {model_calls: 2}};
  });
  const result = await deliver({...turn, message:'请举例并说明出处。'}, null, () => true, false, [0]);
  assert.equal(result.timing.model_calls, 2);
  assert.equal(ws.mock.callCount(), 0);
  assert.equal(post.mock.callCount(), 1);
});
for (const kind of ['saved', 'unsaved', 'unknown']) {
  test('lost final frame — ' + kind, async t => {
    const sent = t.mock.method(socket, 'sendMessage', async () => { throw { sent: true }; });
    const post = t.mock.method(api, 'sendMessage', async () => assert.fail('automatic resend'));
    const read = t.mock.method(api, 'receipt', async (speaker, id) => {
      assert.equal(speaker, 'socrates');
      assert.equal(id, turn.request);
      if (kind === 'unknown') throw new Error('offline');
      return { kind, response: kind === 'saved' ? '原来的回答' : '' };
    });
    const result = await deliver(turn, () => {}, () => true, false, [0]);
    assert.equal(classify(result), kind);
    assert.equal(sent.mock.callCount(), 1);
    assert.equal(read.mock.callCount(), 1);
    assert.equal(post.mock.callCount(), 0);
  });
}

test('manual check retries only receipt lookup while pending', async t => {
  t.mock.method(socket, 'sendMessage', () => assert.fail());
  let n = 0;
  t.mock.method(api, 'receipt', async () => ++n === 1 ? {kind:'pending'} : {kind:'saved', response:'原文'});
  assert.equal((await deliver(turn, null, () => true, true, [0, 0])).response, '原文');
  assert.equal(n, 2);
  await deliver(turn, null, () => false, true, [0]);
  assert.equal(n, 2);
});

test('only before sending can HTTP take over with the same ID', async t => {
  t.mock.method(socket, 'sendMessage', async () => { throw { sent: false }; });
  t.mock.method(api, 'sendMessage', async (_, message, key, id) => {
    assert.equal(id, turn.request);
    return { kind: 'fallback', reason: 'trial_budget', notice: '明日再谈', response: '' };
  });
  assert.equal(classify(await deliver(turn, null, () => true)), 'fallback');
  assert.equal(classify({kind:'fallback', notice:'稍后再试', response:'临时提示'}), 'fallback');
  assert.equal(classify({response:'  '}), 'unknown');
});
