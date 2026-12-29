const NOTEBOOK_KEY = 'philoagents_notebook_v1';

export function getCompanionKey() {
  try {
    let value = localStorage.getItem(NOTEBOOK_KEY);
    if (!value) {
      value = crypto.randomUUID();
      localStorage.setItem(NOTEBOOK_KEY, value);
    }
    return value;
  } catch {
    return null;
  }
}

export function setCompanionKey(value) {
  if (!value) return;
  localStorage.setItem(NOTEBOOK_KEY, value);
}

export function peekCompanionKey() {
  try {
    return localStorage.getItem(NOTEBOOK_KEY);
  } catch {
    return null;
  }
}
