import { getPlayerId } from '../playerId';
import { httpBaseUrl } from './apiBase';
import { authHeaders, forgetSession, getSession } from './session';

class ApiService {
  constructor() {
    this.apiUrl = httpBaseUrl();
  }

  async request(endpoint, method, data, retried = false) {
    const url = `${this.apiUrl}${endpoint}`;
    const options = {
      method,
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
      return this.request(endpoint, method, data, true);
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

  async sendMessage(philosopher, message, companion_key) {
    return this.request('/chat', 'POST', { message, companion_key, philosopher_id: philosopher.id });
  }

  openPortrait(id) {
    const path = id === 'socrates' ? '/socrates/opening' : `/portraits/${encodeURIComponent(id)}/opening`;
    return this.request(path, 'POST', {});
  }

  async getChatHistory(philosopherId) {
    const url =
        `/chat-history/` +
        `${encodeURIComponent(philosopherId)}` +
        `?player_id=${encodeURIComponent(getPlayerId())}`;

    const data = await this.request(url, 'GET');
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
