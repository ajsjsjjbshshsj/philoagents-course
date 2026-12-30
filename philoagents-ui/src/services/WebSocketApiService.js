import { wsBaseUrl } from './apiBase.js';
import { authFrame, forgetSession } from './session.js';

// One authenticated socket per turn, as in the original dialogue manager.
class WebSocketApiService {
  disconnect() {
    this.cancel?.();
    this.cancel = null;
  }

  sendMessage(philosopher, message, onChunk, companion_key, request_id, debate) {
    this.disconnect();
    return new Promise((resolve, reject) => {
      let socket;
      let sent = false;
      let done = false;
      let timeout;
      const finish = (result, error) => {
        if (done) return;
        done = true;
        clearTimeout(timeout);
        this.cancel = null;
        socket?.close();
        if (error) reject(Object.assign(new Error(error), { sent }));
        else resolve(result);
      };
      this.cancel = () => finish(null, 'Cancelled');
      timeout = setTimeout(() => finish(null, 'Connection timeout'), 10000);
      authFrame().then(frame => {
        if (done) return;
        socket = new WebSocket(`${wsBaseUrl()}/ws/chat`);
        socket.onopen = () => {
          if (done) return;
          socket.send(frame);
          socket.send(JSON.stringify({ message, companion_key, request_id, debate, philosopher_id: philosopher.id }));
          sent = true;
          clearTimeout(timeout);
          timeout = setTimeout(() => finish(null, 'Reply timeout'), 120000);
        };
        socket.onmessage = event => {
          if (done) return;
          try {
            const data = JSON.parse(event.data);
            if (data.error) return finish(null, data.error);
            if (data.chunk) onChunk(data.chunk);
            if (typeof data.response === 'string') finish(data);
          } catch (error) {
            finish(null, error.message);
          }
        };
        socket.onclose = event => {
          if (event.code === 4401) forgetSession();
          finish(null, 'Socket closed');
        };
        socket.onerror = () => finish(null, 'Socket failed');
      }).catch(error => finish(null, error.message));
    });
  }
}

export default new WebSocketApiService();
