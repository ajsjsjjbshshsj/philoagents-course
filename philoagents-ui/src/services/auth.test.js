import test from 'node:test';
import assert from 'node:assert/strict';
import { webcrypto } from 'node:crypto';
import {
  applyAccountProgress,
  bindContact,
  bindFormError,
  changePassword,
  changePasswordFormError,
  codeError,
  loginAccount,
  loginFormError,
  normalizeContact,
  passwordError,
  registerAccount,
  registerFormError,
  resetPassword,
  resetPasswordFormError,
  safeReturnPath,
  sendVerificationCode,
} from './auth.js';
import { getCompanionKey } from '../companionKey.js';
import { getPlayerId } from '../playerId.js';

if (!globalThis.crypto) globalThis.crypto = webcrypto;
if (!globalThis.localStorage) {
  const store = new Map();
  globalThis.localStorage = {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: (key) => store.delete(key),
  };
}
if (!globalThis.window) {
  globalThis.window = { location: { protocol: 'http:', hostname: 'localhost' } };
}

function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

test('contact, password and code validators speak Chinese', () => {
  assert.equal(normalizeContact('Reader@Example.com').contact, 'reader@example.com');
  assert.equal(normalizeContact('138 0013 8000').contact, '13800138000');
  assert.match(normalizeContact('not-a-contact').error, /邮箱或手机号|手机号/);
  assert.match(passwordError('short'), /10 到 128/);
  assert.equal(passwordError('  keep-spaces  '), '');
  assert.match(passwordError('long-enough', { confirm: 'different-one' }), /不一致/);
  assert.match(codeError('12ab56'), /6 位/);
  assert.equal(loginFormError({ contact: 'reader@example.com', password: '' }), '请输入密码。');
  assert.equal(
    registerFormError({
      contact: 'reader@example.com',
      password: 'correct-horse',
      confirm: 'correct-horse',
      code: '123456',
      displayName: '读者',
    }),
    '',
  );
  assert.match(
    changePasswordFormError({ current: '', password: 'correct-horse', confirm: 'correct-horse' }),
    /当前密码/,
  );
  assert.equal(
    resetPasswordFormError({
      contact: '13800138000',
      code: '123456',
      password: 'correct-horse',
      confirm: 'correct-horse',
    }),
    '',
  );
  assert.match(
    bindFormError({
      contact: '13800138000',
      code: '123456',
      password: 'correct-horse',
      channel: 'email',
    }),
    /邮箱/,
  );
  assert.equal(safeReturnPath('https://evil.example'), '/3d.html');
  assert.equal(safeReturnPath('/3d.html'), '/3d.html');
});

test('auth API helpers post to the account endpoints', async () => {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, options });
    if (url.endsWith('/auth/verification-codes')) return jsonResponse(202, { status: 'accepted' });
    if (url.endsWith('/auth/login') || url.endsWith('/auth/register')) {
      return jsonResponse(200, {
        account: {
          player_id: '11111111-1111-4111-8111-111111111111',
          companion_key: '22222222-2222-4222-8222-222222222222',
        },
        progress: { notice: '' },
      });
    }
    return jsonResponse(200, { status: 'ok' });
  };

  await sendVerificationCode('reader@example.com', 'register', fetchImpl);
  await registerAccount(
    {
      contact: 'reader@example.com',
      password: 'correct-horse',
      code: '123456',
    },
    fetchImpl,
  );
  await loginAccount({ contact: 'reader@example.com', password: 'correct-horse' }, fetchImpl);
  await changePassword(
    {
      current_password: 'correct-horse',
      new_password: 'battery-staple',
      confirm_password: 'battery-staple',
    },
    fetchImpl,
  );
  await resetPassword(
    {
      contact: 'reader@example.com',
      code: '123456',
      new_password: 'battery-staple',
      confirm_password: 'battery-staple',
    },
    fetchImpl,
  );
  await bindContact(
    { contact: '13800138000', code: '123456', password: 'correct-horse' },
    fetchImpl,
  );

  assert.deepEqual(
    calls.map((item) => item.url.replace(/^.*(\/auth\/.*)$/, '$1')),
    [
      '/auth/verification-codes',
      '/auth/register',
      '/auth/login',
      '/auth/change-password',
      '/auth/reset-password',
      '/auth/bind-contact',
    ],
  );
  for (const call of calls) {
    assert.equal(call.options.credentials, 'include');
  }
  const loginBody = JSON.parse(calls[2].options.body);
  assert.equal(loginBody.player_id, getPlayerId());
  assert.equal(loginBody.companion_key, getCompanionKey());
});

test('account progress switches local player and notebook keys', () => {
  applyAccountProgress({
    account: {
      player_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      companion_key: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
    },
  });
  assert.equal(getPlayerId(), 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
  assert.equal(getCompanionKey(), 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb');
});

test('failed auth responses surface the server detail', async () => {
  const fetchImpl = async () => jsonResponse(401, { detail: '账号或密码不正确' });
  await assert.rejects(
    () => loginAccount({ contact: 'reader@example.com', password: 'correct-horse' }, fetchImpl),
    /账号或密码不正确/,
  );
});
