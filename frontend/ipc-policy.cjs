const { URL } = require('node:url');
const TRACE_MAX_BYTES = 1024 * 1024;

function samePage(actual, expected) {
    try {
        const a = new URL(actual), b = new URL(expected);
        a.search = b.search = ''; a.hash = b.hash = '';
        return a.href === b.href;
    } catch { return false; }
}

function trustedSender(event, window, expectedPage) {
    try {
        return !!window && !window.isDestroyed() && !window.webContents.isDestroyed()
            && event.sender === window.webContents
            && !!event.senderFrame && event.senderFrame === window.webContents.mainFrame
            && samePage(event.senderFrame.url, expectedPage);
    } catch { return false; }
}

function redact(text) {
    return text
        .replace(/\b((?:proxy-)?authorization\s*:\s*)(?:Basic|Bearer)\s+[^\s"'`,;<>]+/gi, '$1[REDACTED]')
        .replace(/\bBearer\s+[^\s"'`,;<>]+/gi, 'Bearer [REDACTED]')
        .replace(/([?&](?:access_token|admin_token|api[_-]?key|token|ticket|password|secret)=)[^&#\s"'<>]*/gi, '$1[REDACTED]')
        .replace(/(\b[\w.-]{0,64}(?:token|ticket|api[_-]?key|authorization|password|secret)["']?\s*[:=]\s*)(?:\[REDACTED\]|"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;}\]]+)/gi, '$1[REDACTED]')
        .replace(/\b(?:sk|fc)-[\w-]{8,}/g, '[REDACTED]')
        .replace(/(https?:\/\/)[^\s/@]+:[^\s/@]+@/gi, '$1[REDACTED]@');
}

function tracePayload(payload) {
    try {
        if (!payload || !Array.isArray(payload.events) || payload.events.length > 1000
            || Object.keys(payload).length !== 1) return null;
        if (payload.events.some((e) => !e || e.type !== 'trace_event'
            || typeof e.event !== 'string' || !e.event.trim() || e.event.length > 160
            || ['trace_id', 'timestamp', 'message', 'tool', 'action', 'path', 'error_type', 'model'].some((key) => e[key] !== undefined && typeof e[key] !== 'string')
            || (e.level !== undefined && !['debug', 'info', 'warning', 'error'].includes(e.level)))) return null;
        let nodes = 50000, bytes = 0;
        const seen = new WeakSet();
        const visit = (value, depth = 0, key = '') => {
            if (--nodes < 0 || depth > 7) throw new Error('Structure limit');
            let result;
            if (typeof value === 'string') {
                if (value.length > 10000) throw new Error('Text limit');
                bytes += Buffer.byteLength(value, 'utf8');
                result = /^data:(image|audio)\//i.test(value) ? '[binary omitted]' : redact(value);
            } else if (value === null || typeof value === 'boolean') result = value;
            else if (typeof value === 'number' && Number.isFinite(value)) result = value;
            else if (value && typeof value === 'object') {
                if (seen.has(value)) throw new Error('Repeated reference');
                seen.add(value);
                if (Array.isArray(value)) {
                    if (value.length > (depth === 1 ? 1000 : 50)) throw new Error('Array limit');
                    result = value.map((v) => visit(v, depth + 1));
                } else {
                    if (![Object.prototype, null].includes(Object.getPrototypeOf(value))) throw new Error('JSON object required');
                    const keys = Object.keys(value);
                    if (keys.length > 50) throw new Error('Entry limit');
                    result = Object.create(null);
                    for (const child of keys) {
                        if (child.length > 100) throw new Error('Key limit');
                        bytes += Buffer.byteLength(child, 'utf8');
                        result[redact(child)] = visit(value[child], depth + 1, child);
                    }
                }
            } else throw new Error('JSON value required');
            if (bytes > TRACE_MAX_BYTES) throw new Error('Byte limit');
            return /(token|ticket|api[_-]?key|authorization|password|secret)/i.test(key) ? '[REDACTED]' : result;
        };
        const result = visit(payload);
        if (Buffer.byteLength(JSON.stringify(result), 'utf8') > TRACE_MAX_BYTES) return null;
        return result;
    } catch { return null; }
}

function motionDefinitions(value) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
    const entries = Object.entries(value);
    if (entries.length > 32) return null;
    let count = 0;
    const result = Object.create(null);
    for (const [group, items] of entries) {
        if (!group || group.length > 80 || !Array.isArray(items) || items.length > 128) return null;
        count += items.length;
        if (count > 2048 || items.some((v) => !v || typeof v.File !== 'string' || v.File.length > 300)) return null;
        result[group] = items.map((v) => ({ File: v.File }));
    }
    return result;
}

function motionSelection(value, definitions) {
    if (!value || typeof value.group !== 'string' || !Number.isInteger(value.index)
        || value.index < 0 || !definitions || !Object.hasOwn(definitions, value.group)
        || value.index >= definitions[value.group].length) return null;
    return { group: value.group, index: value.index };
}

module.exports = { trustedSender, samePage, tracePayload, motionDefinitions, motionSelection, TRACE_MAX_BYTES };
