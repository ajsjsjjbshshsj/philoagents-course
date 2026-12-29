import test from 'node:test';
import assert from 'node:assert/strict';
import { webcrypto } from 'node:crypto';
import {
  OVERWRITE_NOTICE,
  PRIVACY_NOTICE,
  PROGRESS_KEY,
  applyRestoredIdentity,
  formatRecoveryCode,
  hasLocalProgress,
  issueRecoveryCode,
  markLocalProgress,
  notebookHasSavedProgress,
  normalizeRecoveryCode,
  recoveryButtons,
  recoveryInputError,
  restoreRecoveryCode,
  shouldConfirmOverwrite,
  snapshotIdentity,
} from './recovery.js';
import { getCompanionKey } from '../companionKey.js';
import { getPlayerId } from '../playerId.js';

function memoryStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: (key) => store.delete(key),
  };
}

test('recovery codes normalize, format, and keep privacy copy', () => {
  const raw = 'abcd-efgh-jkmn-pqrs-tvwx-yz01-2345-6789';
  assert.equal(normalizeRecoveryCode(raw), 'ABCDEFGHJKMNPQRSTVWXYZ0123456789');
  assert.equal(formatRecoveryCode('ABCDEFGHJKMNPQRSTVWXYZ0123456789'), 'ABCD-EFGH-JKMN-PQRS-TVWX-YZ01-2345-6789');
  assert.equal(normalizeRecoveryCode('OOOO-IIII-LLLL-0000-1111-2222-3333-4444'), '00001111111100001111222233334444');
  assert.match(PRIVACY_NOTICE, /私人进度钥匙/);
  assert.match(OVERWRITE_NOTICE, /覆盖本机身份/);
});

test('blank auto identity does not count as local progress', () => {
  const empty = memoryStorage();
  assert.equal(hasLocalProgress(empty), false);
  assert.equal(shouldConfirmOverwrite(empty), false);

  const blank = memoryStorage({
    philoagents_player_id: 'auto-player',
    philoagents_notebook_v1: 'auto-notebook',
    philoagents_session: '{"token":"auto"}',
  });
  assert.equal(hasLocalProgress(blank), false);
  assert.equal(shouldConfirmOverwrite(blank), false);
});

test('saved progress or a previous visit asks before overwrite', () => {
  const storage = memoryStorage({
    philoagents_player_id: 'old-player',
    philoagents_notebook_v1: 'old-key',
    philoagents_session: '{"token":"old"}',
  });
  markLocalProgress(storage);
  assert.equal(storage.getItem(PROGRESS_KEY), '1');
  assert.equal(shouldConfirmOverwrite(storage), true);

  const returning = memoryStorage({
    philoagents_player_id: 'visited-player',
  });
  assert.equal(
    shouldConfirmOverwrite(returning, snapshotIdentity(returning)),
    true,
  );
  assert.equal(notebookHasSavedProgress({ notes: [{ text: '记住这一问' }] }), true);
  assert.equal(notebookHasSavedProgress({ notes: [], rapport: { points: 0 } }), false);
});

test('restore rewrites identity after a confirmed overwrite', () => {
  const storage = memoryStorage({
    philoagents_player_id: 'old-player',
    philoagents_notebook_v1: 'old-key',
    philoagents_session: '{"token":"old"}',
  });
  const previous = globalThis.localStorage;
  globalThis.localStorage = storage;
  try {
    applyRestoredIdentity({
      player_id: 'restored-player',
      companion_key: '11111111-1111-4111-8111-111111111111',
      token: 'new-token',
      expires_at: 1e12,
    }, storage);
    assert.equal(getPlayerId(), 'restored-player');
    assert.equal(getCompanionKey(), '11111111-1111-4111-8111-111111111111');
    assert.equal(JSON.parse(storage.getItem('philoagents_session')).token, 'new-token');
    assert.equal(storage.getItem(PROGRESS_KEY), '1');
  } finally {
    globalThis.localStorage = previous;
  }
});

test('empty or malformed recovery codes fail before overwrite confirm', () => {
  assert.equal(recoveryInputError(''), '请输入恢复码。');
  assert.equal(recoveryInputError('   '), '请输入恢复码。');
  assert.equal(recoveryInputError('not-a-code'), '恢复码格式不正确。');
  assert.equal(recoveryInputError('!!!!-!!!!-!!!!-!!!!-!!!!-!!!!-!!!!-!!!!'), '恢复码格式不正确。');
  assert.equal(recoveryInputError('ABCD-EFGH-JKMN-PQRS-TVWX-YZ01-2345-6789'), '');
});

test('issued recovery codes hide the generate button', () => {
  assert.deepEqual(recoveryButtons({ hasCode: false, showingCode: false }), {
    issue: true,
    copy: false,
    rotate: false,
    revoke: false,
  });
  assert.deepEqual(recoveryButtons({ hasCode: true, showingCode: false }), {
    issue: false,
    copy: false,
    rotate: true,
    revoke: true,
  });
  assert.deepEqual(recoveryButtons({ hasCode: true, showingCode: true }), {
    issue: false,
    copy: true,
    rotate: true,
    revoke: true,
  });
});

test('issue and restore talk to the recovery endpoints', async (t) => {
  const storage = memoryStorage();
  const calls = [];
  for (const [key, value] of Object.entries({
    crypto: webcrypto,
    localStorage: storage,
    window: { PHILOAGENTS_API_URL: 'https://trial.invalid', location: { protocol: 'https:', hostname: 'trial.invalid' } },
    fetch: async (url, opts) => {
      calls.push([url, JSON.parse(opts.body)]);
      if (String(url).endsWith('/session')) {
        return { ok: true, json: async () => ({ token: 'sess', expires_at: 1e12, player_id: storage.getItem('philoagents_player_id') }) };
      }
      if (String(url).endsWith('/recovery/issue')) {
        return { ok: true, json: async () => ({ code: 'ABCD-EFGH-JKMN-PQRS-TVWX-YZ01-2345-6789' }) };
      }
      if (String(url).endsWith('/recovery/restore')) {
        return {
          ok: true,
          json: async () => ({
            player_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
            companion_key: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
            token: 'restored',
            expires_at: 1e12,
          }),
        };
      }
      return { ok: false, status: 400, json: async () => ({ detail: '恢复码无效或已作废' }) };
    },
  })) {
    const old = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { value, configurable: true });
    t.after(() => (old ? Object.defineProperty(globalThis, key, old) : delete globalThis[key]));
  }

  const issued = await issueRecoveryCode();
  assert.equal(issued.code, 'ABCD-EFGH-JKMN-PQRS-TVWX-YZ01-2345-6789');
  assert.equal(storage.getItem(PROGRESS_KEY), '1');
  const restored = await restoreRecoveryCode(issued.code);
  applyRestoredIdentity(restored, storage);
  assert.equal(getPlayerId(), 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
  assert.equal(getCompanionKey(), 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb');
  assert.equal(calls.some(([url]) => String(url).endsWith('/recovery/issue')), true);
  assert.equal(calls.some(([url, body]) => String(url).endsWith('/recovery/restore') && body.code === issued.code), true);
});

test('offline recovery requests use a Chinese error', async (t) => {
  const storage = memoryStorage();
  for (const [key, value] of Object.entries({
    crypto: webcrypto,
    localStorage: storage,
    window: { PHILOAGENTS_API_URL: 'https://trial.invalid', location: { protocol: 'https:', hostname: 'trial.invalid' } },
    fetch: async () => {
      throw new TypeError('Failed to fetch');
    },
  })) {
    const old = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { value, configurable: true });
    t.after(() => (old ? Object.defineProperty(globalThis, key, old) : delete globalThis[key]));
  }
  await assert.rejects(() => issueRecoveryCode(), /暂时无法连接服务/);
});
