// 3D 前端的聊天客户端：复用现有 session / apiBase 机制（player_id UUID +
// /session 签发 token），优先走 WebSocket 流式，失败降级 HTTP /chat，
// 再失败由调用方切到演示模式。后端接口与 Phaser 版完全一致。
import { httpBaseUrl } from '../services/apiBase';
import { authHeaders, forgetSession, getSession } from '../services/session';
import { getPlayerId } from '../playerId';
import WebSocketApiService from '../services/WebSocketApiService';

const HTTP_TIMEOUT_MS = 30000;
const WS_FIRST_CHUNK_TIMEOUT_MS = 20000;

export class BackendUnavailable extends Error {}

async function httpChat(philosopher, message) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), HTTP_TIMEOUT_MS);
  try {
    const response = await fetch(`${httpBaseUrl()}/chat`, {
      method: 'POST',
      headers: await authHeaders(),
      body: JSON.stringify({
        message,
        philosopher_id: philosopher.id,
        player_id: getPlayerId(),
      }),
      signal: controller.signal,
    });
    if (response.status === 401) {
      // token 失效（服务端换了 SESSION_SECRET）：清掉重签一次再试
      forgetSession();
      await getSession(true);
      return httpChatOnce(philosopher, message);
    }
    if (!response.ok) throw new BackendUnavailable(`HTTP ${response.status}`);
    const data = await response.json();
    if (!data.response) throw new BackendUnavailable('empty response');
    return data.response;
  } catch (error) {
    if (error instanceof BackendUnavailable) throw error;
    throw new BackendUnavailable(error.message || 'network error');
  } finally {
    clearTimeout(timer);
  }
}

async function httpChatOnce(philosopher, message) {
  const response = await fetch(`${httpBaseUrl()}/chat`, {
    method: 'POST',
    headers: await authHeaders(),
    body: JSON.stringify({
      message,
      philosopher_id: philosopher.id,
      player_id: getPlayerId(),
    }),
  });
  if (!response.ok) throw new BackendUnavailable(`HTTP ${response.status}`);
  const data = await response.json();
  return data.response;
}

// WebSocket 流式：onChunk 收到增量文本。长时间没有首个 chunk 视为后端不可用，
// 抛错让调用方降级；已经收到 chunk 后就等它说完，不再重复发送。
function wsChat(philosopher, message, onChunk) {
  return new Promise((resolve, reject) => {
    let text = '';
    let settled = false;
    const firstChunkTimer = setTimeout(() => {
      if (!text && !settled) {
        settled = true;
        WebSocketApiService.disconnect();
        reject(new BackendUnavailable('websocket timeout'));
      }
    }, WS_FIRST_CHUNK_TIMEOUT_MS);

    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(firstChunkTimer);
      WebSocketApiService.disconnect();
      if (text) resolve(text);
      else reject(new BackendUnavailable('empty websocket response'));
    };

    WebSocketApiService.sendMessage(philosopher, message, {
      onChunk: (chunk) => {
        text += chunk;
        if (onChunk) onChunk(text);
      },
      onMessage: finish,
      // WebSocketApiService 只在传了 onStreamingStart 时才注册 streaming 回调，
      // 而后端收尾帧是 {response, streaming:false}，靠 onStreamingEnd 收尾。
      onStreamingStart: () => {},
      onStreamingEnd: finish,
    }).then((fallback) => {
      // sendMessage 内部吞掉连接错误并返回兜底文案；没有 chunk 就说明没连上
      if (!text && fallback) {
        if (!settled) {
          settled = true;
          clearTimeout(firstChunkTimer);
          reject(new BackendUnavailable('websocket unavailable'));
        }
      }
    }).catch(() => {
      if (!settled) {
        settled = true;
        clearTimeout(firstChunkTimer);
        reject(new BackendUnavailable('websocket error'));
      }
    });
  });
}

/**
 * 发送一轮对话。成功返回 { text, source: 'ws' | 'http' }；
 * 后端不可达时抛 BackendUnavailable，调用方据此切演示模式。
 */
export async function sendChat(philosopher, message, onChunk) {
  try {
    const text = await wsChat(philosopher, message, onChunk);
    return { text, source: 'ws' };
  } catch (wsError) {
    const text = await httpChat(philosopher, message);
    if (onChunk) onChunk(text);
    return { text, source: 'http' };
  }
}

/** 拉取与某位哲学家的历史对话；后端不可达时返回 null（不抛错）。 */
export async function loadHistory(philosopherId) {
  try {
    const url = `${httpBaseUrl()}/chat-history/${encodeURIComponent(philosopherId)}`
      + `?player_id=${encodeURIComponent(getPlayerId())}`;
    const response = await fetch(url, { headers: await authHeaders() });
    if (!response.ok) return null;
    const data = await response.json();
    return Array.isArray(data.turns) ? data.turns : null;
  } catch (error) {
    return null;
  }
}
