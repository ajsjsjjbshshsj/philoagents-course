// Both services used to resolve the API origin on their own; the session fetch needs the
// same answer, so the rules live here once.
const builtOrigin = typeof __PHILOAGENTS_API_ORIGIN__ === 'string' ? __PHILOAGENTS_API_ORIGIN__ : '';

export function httpBaseUrl() {
    if (window.PHILOAGENTS_API_URL) {
        return window.PHILOAGENTS_API_URL;
    }

    if (builtOrigin) return builtOrigin;

    if (window.location.protocol === 'https:') {
        const currentHostname = window.location.hostname;
        return `https://${currentHostname.replace('8080', '8000')}`;
    }

    const host = window.location.hostname || 'localhost';
    return `http://${host}:8000`;
}

export function wsBaseUrl() {
    if (window.PHILOAGENTS_WS_URL) {
        return window.PHILOAGENTS_WS_URL;
    }

    const origin = window.PHILOAGENTS_API_URL || builtOrigin;
    if (origin) return origin.replace(/^http/, 'ws');

    if (window.location.protocol === 'https:') {
        const currentHostname = window.location.hostname;
        return `wss://${currentHostname.replace('8080', '8000')}`;
    }

    const host = window.location.hostname || 'localhost';
    return `ws://${host}:8000`;
}
