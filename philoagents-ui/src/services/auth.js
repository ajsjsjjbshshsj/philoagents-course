import { getCompanionKey, setCompanionKey } from '../companionKey.js';
import { getPlayerId, setPlayerId } from '../playerId.js';
import { httpBaseUrl } from './apiBase.js';
import { forgetSession } from './session.js';
import { markLocalProgress } from './recovery.js';

const EMAIL_RE = /^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$/i;
const PHONE_RE = /^1[3-9]\d{9}$/;
const CODE_RE = /^[0-9]{6}$/;

export const PASSWORD_HINT = '密码长度需为 10 到 128 位，不会自动去掉空格。';

export function normalizeContact(raw) {
  const value = String(raw || '').trim();
  if (!value) return { ok: false, error: '请输入邮箱或手机号。' };
  if (value.includes('@')) {
    const email = value.toLowerCase();
    if (email.length > 254 || !EMAIL_RE.test(email)) {
      return { ok: false, error: '请输入有效的邮箱地址。' };
    }
    return { ok: true, channel: 'email', contact: email };
  }
  let digits = value.replace(/[\s\-]/g, '');
  if (digits.startsWith('+86')) digits = digits.slice(3);
  else if (digits.startsWith('86') && digits.length === 13) digits = digits.slice(2);
  if (!PHONE_RE.test(digits)) return { ok: false, error: '请输入有效的手机号。' };
  return { ok: true, channel: 'phone', contact: digits };
}

export function passwordError(password, { confirm } = {}) {
  if (typeof password !== 'string' || password.length < 10 || password.length > 128) {
    return PASSWORD_HINT;
  }
  if (confirm !== undefined && password !== confirm) return '两次输入的新密码不一致。';
  return '';
}

export function codeError(code) {
  if (!CODE_RE.test(String(code || ''))) return '请输入 6 位数字验证码。';
  return '';
}

export function displayNameError(name) {
  const value = String(name || '').trim();
  if (value.length > 40) return '昵称最多 40 个字。';
  return '';
}

export function loginFormError({ contact, password }) {
  const parsed = normalizeContact(contact);
  if (!parsed.ok) return parsed.error;
  if (typeof password !== 'string' || !password) return '请输入密码。';
  return '';
}

export function registerFormError({ contact, password, confirm, code, displayName }) {
  const parsed = normalizeContact(contact);
  if (!parsed.ok) return parsed.error;
  const secret = passwordError(password, { confirm });
  if (secret) return secret;
  const otp = codeError(code);
  if (otp) return otp;
  return displayNameError(displayName);
}

export function changePasswordFormError({ current, password, confirm }) {
  if (typeof current !== 'string' || !current) return '请输入当前密码。';
  return passwordError(password, { confirm });
}

export function resetPasswordFormError({ contact, code, password, confirm }) {
  const parsed = normalizeContact(contact);
  if (!parsed.ok) return parsed.error;
  const otp = codeError(code);
  if (otp) return otp;
  return passwordError(password, { confirm });
}

export function bindFormError({ contact, code, password, channel }) {
  const parsed = normalizeContact(contact);
  if (!parsed.ok) return parsed.error;
  if (channel && parsed.channel !== channel) {
    return channel === 'email' ? '请输入有效的邮箱地址。' : '请输入有效的手机号。';
  }
  const otp = codeError(code);
  if (otp) return otp;
  if (typeof password !== 'string' || !password) return '请输入当前密码。';
  return '';
}

export function safeReturnPath(raw) {
  const value = String(raw || '').trim();
  if (!value.startsWith('/') || value.startsWith('//') || value.includes('\\')) return '/3d.html';
  return value;
}

function offline(error) {
  return error?.name === 'TypeError' || /Failed to fetch|NetworkError/.test(error?.message || '');
}

export async function authRequest(path, { method = 'GET', body } = {}, fetchImpl = fetch) {
  try {
    const response = await fetchImpl(`${httpBaseUrl()}${path}`, {
      method,
      credentials: 'include',
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(data.detail || `请求失败：HTTP ${response.status}`);
      error.status = response.status;
      throw error;
    }
    return data;
  } catch (error) {
    if (offline(error)) throw new Error('暂时无法连接服务，请稍后重试。');
    throw error;
  }
}

export function currentProgress() {
  return {
    player_id: getPlayerId(),
    companion_key: getCompanionKey(),
  };
}

export function applyAccountProgress(payload, storage = globalThis.localStorage) {
  const account = payload?.account || payload;
  if (!account?.player_id || !account?.companion_key) return payload;
  const switched =
    getPlayerId() !== account.player_id || getCompanionKey() !== account.companion_key;
  setPlayerId(account.player_id);
  setCompanionKey(account.companion_key);
  if (switched) forgetSession();
  markLocalProgress(storage);
  return payload;
}

export function fetchMe(fetchImpl) {
  return authRequest('/auth/me', {}, fetchImpl);
}

export function sendVerificationCode(contact, purpose, fetchImpl) {
  return authRequest(
    '/auth/verification-codes',
    { method: 'POST', body: { contact, purpose } },
    fetchImpl,
  );
}

export function registerAccount(fields, fetchImpl) {
  return authRequest(
    '/auth/register',
    { method: 'POST', body: { ...fields, ...currentProgress() } },
    fetchImpl,
  ).then(applyAccountProgress);
}

export function loginAccount(fields, fetchImpl) {
  return authRequest(
    '/auth/login',
    { method: 'POST', body: { ...fields, ...currentProgress() } },
    fetchImpl,
  ).then(applyAccountProgress);
}

export function logoutAccount(fetchImpl) {
  return authRequest('/auth/logout', { method: 'POST', body: {} }, fetchImpl);
}

export function changePassword(fields, fetchImpl) {
  return authRequest('/auth/change-password', { method: 'POST', body: fields }, fetchImpl);
}

export function resetPassword(fields, fetchImpl) {
  return authRequest('/auth/reset-password', { method: 'POST', body: fields }, fetchImpl);
}

export function bindContact(fields, fetchImpl) {
  return authRequest('/auth/bind-contact', { method: 'POST', body: fields }, fetchImpl);
}

export async function syncLoggedInProgress(fetchImpl) {
  try {
    const me = await fetchMe(fetchImpl);
    applyAccountProgress(me);
    return me;
  } catch (error) {
    if (error.status === 401) return null;
    throw error;
  }
}
