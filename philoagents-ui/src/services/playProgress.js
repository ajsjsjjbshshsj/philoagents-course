import { getPlayerId } from '../playerId.js';

// One tab, one player. Never persist auth, a model stream or the whole NPC object.
const name = slot => 'philo-play/1/' + slot;
export function readPlay(slot) {
  try {
    const entry = JSON.parse(sessionStorage.getItem(name(slot)));
    if (entry?.owner === getPlayerId()) return entry.data;
  } catch { /* Private browsing or malformed data. Use memory only. */ }
}

export function writePlay(slot, data, owner = getPlayerId()) {
  if (owner !== getPlayerId()) return;
  try {
    if (data == null) sessionStorage.removeItem(name(slot));
    else sessionStorage.setItem(name(slot), JSON.stringify({ owner, data }));
  } catch {
    try { sessionStorage.removeItem(name(slot)); } catch { /* Storage disabled. */ }
  }
}
