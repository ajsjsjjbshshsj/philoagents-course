import { getPlayerId } from '../playerId.js';
import { httpBaseUrl } from './apiBase.js';
import { authHeaders, forgetSession, getSession } from './session.js';

class ApiService {
  async request(endpoint, method, data, retried = false, signal) {
    const url = `${httpBaseUrl()}${endpoint}`;
    const options = {
      method, signal,
      // player_id is still sent for the benefit of a server running without
      // SESSION_SECRET; an authenticated one takes the identity from the token instead.
      headers: await authHeaders(),
      body: data ? JSON.stringify({ ...data, player_id: getPlayerId() }) : undefined,
    };

    const response = await fetch(url, options);

    if (response.status === 401 && !retried) {
      // A rotated server secret invalidates every stored token; mint one and try again
      // rather than leaving the player stuck on a dead session.
      forgetSession();
      await getSession(true);
      return this.request(endpoint, method, data, true, signal);
    }

    if (!response.ok) {
      if (response.status === 409) throw new Error("记录已更新，请重新打开札记。");
      throw new Error(`API error: ${response.status} ${response.statusText}`);
    }

    return response.json();
  }

  companion(id, key, data = {}) {
    return this.request('/companions/' + encodeURIComponent(id), 'POST', { ...data, companion_key: key });
  }

  async sendMessage(philosopher, message, companion_key, request_id, debate) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 50000);
    try {
      return await this.request('/chat', 'POST', { message, companion_key, request_id, debate,
        philosopher_id: philosopher.id }, false, controller.signal);
    } finally {
      clearTimeout(timeout);
    }
  }

  receipt(speaker, request_id, signal) {
    return this.request('/chat-history/' + encodeURIComponent(speaker) + '/receipt',
      'POST', { request_id }, false, signal);
  }

  openPortrait(id) {
    const path = id === 'socrates' ? '/socrates/opening' : `/portraits/${encodeURIComponent(id)}/opening`;
    return this.request(path, 'POST', {});
  }

  async getChatHistory(philosopherId, signal) {
    const url =
        `/chat-history/` +
        `${encodeURIComponent(philosopherId)}` +
        `?player_id=${encodeURIComponent(getPlayerId())}`;

    const data = await this.request(url, 'GET', undefined, false, signal);
    return data.turns;
  }

  async resetMemory() {
    try {
      return await this.request('/reset-memory', 'POST', {});
    } catch (error) {
      console.error('Error resetting memory:', error);
      throw error;
    }
  }
}

export default new ApiService();
