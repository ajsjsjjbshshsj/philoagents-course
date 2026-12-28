import { authHeaders, getSession } from './session.js';
import { httpBaseUrl } from './apiBase.js';

// Only the 3D entry initializes a visit. No offline queue or tracking cookies.
let visit = null;
let device;
let start;
let frames;
let sampled = false;

export function offerTrialStats(button) {
  if (typeof __TRIAL_STATS__ === 'undefined' || !__TRIAL_STATS__ ||
      navigator.doNotTrack === '1' || navigator.globalPrivacyControl ||
      !globalThis.crypto?.randomUUID) return null;
  const label = document.createElement('label');
  label.style.cssText = 'display:block;font:12px/1.5 system-ui;color:#eadac1;margin:6px auto';
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.autocomplete = 'off';
  input.checked = false;
  label.append(input, ' 自愿提供试玩操作与性能统计（不含对话内容，保留 30 天）');
  button.before(label);
  return input;
}

export function beginVisit(touch) {
  if (visit) return;
  visit = crypto.randomUUID();
  device = touch ? 'touch' : 'desktop';
  track('enter');
  document.addEventListener('visibilitychange', () => { start = undefined; });
}

export async function track(name, speaker, firstMs, fps) {
  if (!visit) return;
  try {
    const body = JSON.stringify({
      visit, device, event_id: crypto.randomUUID(), name, speaker,
      first_ms: firstMs, fps,
    });
    const send = async () => fetch(httpBaseUrl() + '/events', {
      method: 'POST', headers: await authHeaders(), body,
      keepalive: true, referrerPolicy: 'no-referrer', signal: globalThis.AbortSignal?.timeout?.(4000)
    });
    // A stale signed session otherwise loses the enter event and the whole funnel.
    if ((await send()).status === 401) {
      await getSession(true);
      await send();
    }
  } catch {
    // Telemetry is expendable. Never block gameplay or retry transport errors.
  }
}

export function sampleFrame(roaming) {
  if (!visit || sampled) return;
  if (!roaming || document.hidden) {
    start = undefined;
    return;
  }
  const now = performance.now();
  if (start === undefined) {
    start = now;
    frames = 0;
    return;
  }
  frames++;
  if (now - start >= 5000) {
    sampled = true;
    track('fps', undefined, undefined, Math.min(360, Math.round(frames * 1000 / (now - start))));
  }
}
