import api from './ApiService.js';
import socket from './WebSocketApiService.js';

export function classify(result) {
  if (result?.kind === 'fallback' && result.notice) return 'fallback';
  if (result?.kind === 'unsaved') return 'unsaved';
  if (result?.kind === 'pending') return 'pending';
  if ((!result?.kind || result.kind === 'saved') && result?.response?.trim()) return 'saved';
  return 'unknown';
}

export async function deliver(turn, onChunk, current, checkOnly = false, delays = [0, 800, 1800]) {
  const { npc, message, key, request, debate } = turn;
  if (!checkOnly) {
    let result;
    // Sourced answers are buffered until validated. Reuse the HTTP connection
    // instead of opening a fresh socket for a single final response.
    const buffered = /出处|原文|依据的作品|文献|《|which (?:book|work)|cite .*sources?/i.test(message);
    try {
      result = buffered
        ? await api.sendMessage(npc, message, key, request, debate)
        : await socket.sendMessage(npc, message, onChunk, key, request, debate);
    } catch (error) {
      if (!current()) return;
      // Only a socket which never sent the turn may fall back to HTTP.
      if (!buffered && error.sent === false) {
        try {
          result = await api.sendMessage(npc, message, key, request, debate);
        } catch {
          // An HTTP response can also be lost after the server committed.
        }
      }
    }
    if (['saved', 'fallback', 'unsaved'].includes(classify(result))) return result;
  }

  for (const delay of delays) {
    if (delay) await new Promise(resolve => setTimeout(resolve, delay));
    if (!current()) return;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      const result = await api.receipt(npc.id, request, controller.signal);
      if (['saved', 'fallback', 'unsaved'].includes(classify(result))) return result;
    } catch {
      // A missing connection says nothing about whether the turn was saved.
      break;
    } finally {
      clearTimeout(timeout);
    }
  }
  return { kind: 'unknown' };
}
