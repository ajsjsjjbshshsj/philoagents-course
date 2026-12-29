import { getPlayerId, setPlayerId } from '../playerId.js';
import { getCompanionKey, setCompanionKey } from '../companionKey.js';
import { httpBaseUrl } from './apiBase.js';
import { adoptSession, authHeaders, forgetSession, getSession } from './session.js';

const PLAYER_ID_KEY = 'philoagents_player_id';
const SESSION_KEY = 'philoagents_session';
const NOTEBOOK_KEY = 'philoagents_notebook_v1';
export const PROGRESS_KEY = 'philoagents_local_progress';
const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

export const PRIVACY_NOTICE =
  '恢复码相当于私人进度钥匙。一旦泄露，别人就能看到你的私人对话和札记。';

export const OVERWRITE_NOTICE =
  '当前浏览器已有本地进度。导入恢复码会覆盖本机身份，这台设备上未另行保存的进度将无法找回。确定继续？';

function readItem(storage, key) {
  try {
    return storage?.getItem(key) || '';
  } catch {
    return '';
  }
}

export function snapshotIdentity(storage = globalThis.localStorage) {
  return {
    player: readItem(storage, PLAYER_ID_KEY),
    session: readItem(storage, SESSION_KEY),
    notebook: readItem(storage, NOTEBOOK_KEY),
    progress: readItem(storage, PROGRESS_KEY),
  };
}

// Capture identity before 3D init or the recovery panel auto-creates blank keys.
const PAGE_BOOT = snapshotIdentity();

export function normalizeRecoveryCode(raw) {
  if (!raw) return '';
  let out = '';
  for (const char of String(raw).toUpperCase()) {
    if (char === ' ' || char === '-') continue;
    const mapped = char === 'O' ? '0' : char === 'I' || char === 'L' ? '1' : char;
    if (!ALPHABET.includes(mapped)) return '';
    out += mapped;
  }
  return out.length === 32 ? out : '';
}

export function formatRecoveryCode(raw) {
  const normalized = normalizeRecoveryCode(raw);
  if (!normalized) return '';
  return normalized.match(/.{4}/g).join('-');
}

export function recoveryInputError(raw) {
  const trimmed = String(raw || '').trim();
  if (!trimmed) return '请输入恢复码。';
  if (!normalizeRecoveryCode(trimmed)) return '恢复码格式不正确。';
  return '';
}

export function markLocalProgress(storage = globalThis.localStorage) {
  try {
    storage.setItem(PROGRESS_KEY, '1');
  } catch {
    /* ignore quota / private-mode failures */
  }
}

export function notebookHasSavedProgress(doc) {
  if (!doc) return false;
  return Boolean(
    (Array.isArray(doc.notes) && doc.notes.length) ||
      doc.pending ||
      (doc.rapport && Number(doc.rapport.points) > 0),
  );
}

function identityPresent(snapshot) {
  return Boolean(
    snapshot?.player || snapshot?.session || snapshot?.notebook || snapshot?.progress,
  );
}

export function hasLocalProgress(
  storage = globalThis.localStorage,
  preexisting = storage === globalThis.localStorage ? PAGE_BOOT : null,
) {
  try {
    if (readItem(storage, PROGRESS_KEY)) return true;
    // A previous visit already stored identity keys. Keys created after this
    // page loaded are treated as a blank auto-initialized identity.
    return identityPresent(preexisting);
  } catch {
    return false;
  }
}

export function shouldConfirmOverwrite(
  storage = globalThis.localStorage,
  preexisting = storage === globalThis.localStorage ? PAGE_BOOT : null,
) {
  return hasLocalProgress(storage, preexisting);
}

export function recoveryButtons({ hasCode = false, showingCode = false } = {}) {
  return {
    issue: !hasCode,
    copy: Boolean(showingCode),
    rotate: Boolean(hasCode),
    revoke: Boolean(hasCode),
  };
}

export function applyRestoredIdentity(payload, storage = globalThis.localStorage) {
  if (!payload?.player_id || !payload?.companion_key) {
    throw new Error('恢复结果不完整');
  }
  setPlayerId(payload.player_id);
  setCompanionKey(payload.companion_key);
  if (payload.token && payload.expires_at) {
    adoptSession({
      token: payload.token,
      expires_at: payload.expires_at,
      player_id: payload.player_id,
    });
  } else {
    forgetSession();
  }
  storage.setItem(PLAYER_ID_KEY, payload.player_id);
  markLocalProgress(storage);
  return {
    player_id: getPlayerId(),
    companion_key: getCompanionKey(),
  };
}

function offline(error) {
  return error?.name === 'TypeError' || /Failed to fetch|NetworkError|无法开始会话/.test(error?.message || '');
}

async function recoveryRequest(path, body, retried = false) {
  try {
    await getSession();
    const response = await fetch(`${httpBaseUrl()}${path}`, {
      method: 'POST',
      headers: await authHeaders(),
      body: JSON.stringify({ ...body, player_id: getPlayerId() }),
    });
    if (response.status === 401 && !retried) {
      forgetSession();
      await getSession(true);
      return recoveryRequest(path, body, true);
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(data.detail || `无法完成找回：HTTP ${response.status}`);
      error.status = response.status;
      throw error;
    }
    return data;
  } catch (error) {
    if (offline(error)) throw new Error('暂时无法连接服务，请稍后重试。');
    throw error;
  }
}

export function recoveryStatus() {
  return recoveryRequest('/recovery/status', {});
}

export function issueRecoveryCode() {
  const companion_key = getCompanionKey();
  if (!companion_key) throw new Error('当前浏览器无法保存札记标识');
  return recoveryRequest('/recovery/issue', { companion_key }).then((data) => {
    markLocalProgress();
    return data;
  });
}

export function revokeRecoveryCode() {
  return recoveryRequest('/recovery/revoke', {});
}

export function restoreRecoveryCode(code) {
  return recoveryRequest('/recovery/restore', { code });
}
