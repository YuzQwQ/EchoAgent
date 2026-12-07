const { createHmac, randomBytes, randomUUID } = require('node:crypto');

const SOURCE_OPTIONS = { types: ['window'], thumbnailSize: { width: 0, height: 0 }, fetchWindowIcons: false };
const MAX_SOURCES = 200;
const MAX_BLOCKED_WINDOWS = 200;
const RECHECK_INTERVAL_MS = 1000;

function captureHandle(id) {
    // Electron's other_id can vary within one top-level window; the grant still uses the full source ID.
    return typeof id === 'string' ? /^window:(-?[1-9]\d{0,19}):-?\d{1,20}$/.exec(id)?.[1] : undefined;
}

function localHandle(id) {
    return typeof id === 'string' ? /^local-window:(-?[1-9]\d{0,19})$/.exec(id)?.[1] : undefined;
}

function validInstanceId(instanceId) {
    return typeof instanceId === 'string' && /^[a-f0-9]{64}$/.test(instanceId);
}

class CaptureController {
    constructor(getSources, onRevoke = () => {}, readWindowInventory = async () => null) {
        this.getSources = () => getSources(SOURCE_OPTIONS);
        this.onRevoke = onRevoke;
        this.readWindowInventory = readWindowInventory;
        this.instanceKey = randomBytes(32);
        this.blockedWindows = new Map();
        this.ruleRequests = new Map();
        this.inhibited = new Set();
        this.recheck = null;
        this.pendingSelection = null;
        this.selected = null;
        this.generation = 0;
    }
    metadata(source) {
        if (!source || typeof source.id !== 'string' || !/^window:[\w:.-]{1,160}$/.test(source.id)) return null;
        return { id: source.id, name: String(source.name || '未命名窗口').slice(0, 160), kind: 'window' };
    }
    async availableSources() {
        return (await this.getSources()).map((s) => this.metadata(s)).filter(Boolean).slice(0, MAX_SOURCES);
    }
    async list() {
        const sources = await this.availableSources();
        const windows = await this.readWindowInventory();
        const listedHandles = new Set();
        for (const source of sources) {
            const handle = captureHandle(source.id);
            if (handle) listedHandles.add(handle);
            const native = windows?.get(handle);
            source.status = native?.status || (windows && handle ? 'unavailable' : 'unknown');
            this.describeWindow(source, handle, native);
        }
        for (const [handle, native] of windows || []) {
            if (sources.length >= MAX_SOURCES) break;
            if (listedHandles.has(handle) || !native.title) continue;
            // A native window absent from Electron's list is display-only.
            const source = {
                id: `local-window:${handle}`,
                name: native.title,
                kind: 'window',
                status: native.status === 'minimized' ? 'minimized' : 'unavailable',
            };
            this.describeWindow(source, handle, native);
            sources.push(source);
        }
        return sources;
    }
    instanceId(handle, native) {
        if (!handle || !native?.identity) return null;
        return createHmac('sha256', this.instanceKey).update(`${handle}:${native.identity}`).digest('hex');
    }
    isBlocked(instanceId) {
        return this.blockedWindows.has(instanceId) || this.ruleRequests.get(instanceId)?.blocked === true;
    }
    describeWindow(source, handle, native) {
        const instanceId = this.instanceId(handle, native);
        source.permission = this.isBlocked(instanceId) ? 'blocked'
            : this.selected?.instanceId === instanceId ? 'allowed' : 'unapproved';
        if (instanceId) source.instanceId = instanceId;
        if (native?.appName) source.appName = native.appName;
    }
    async setBlocked(id, instanceId, blocked) {
        const nativeOnlyHandle = localHandle(id);
        const handle = nativeOnlyHandle || captureHandle(id);
        if (!handle || !validInstanceId(instanceId) || typeof blocked !== 'boolean') return false;
        if (!this.ruleRequests.has(instanceId) && this.ruleRequests.size >= MAX_BLOCKED_WINDOWS) return false;
        const request = { blocked };
        this.ruleRequests.set(instanceId, request);
        if (blocked && (this.selected?.instanceId === instanceId && this.selected.handle === handle ||
            this.pendingSelection?.instanceId === instanceId && this.pendingSelection.handle === handle)) {
            this.revoke();
        }
        try {
            const windows = await this.readWindowInventory({ fresh: true });
            const native = windows?.get(handle);
            if (this.ruleRequests.get(instanceId) !== request || this.instanceId(handle, native) !== instanceId ||
                (nativeOnlyHandle && !native.title)) return false;
            if (blocked) {
                for (const [previous, previousHandle] of this.blockedWindows) {
                    const current = this.instanceId(previousHandle, windows.get(previousHandle));
                    if (current && current !== previous) this.blockedWindows.delete(previous);
                }
                if (!this.blockedWindows.has(instanceId) && this.blockedWindows.size >= MAX_BLOCKED_WINDOWS) return false;
                this.blockedWindows.set(instanceId, handle);
            } else {
                this.blockedWindows.delete(instanceId);
            }
            return true;
        } finally {
            if (this.ruleRequests.get(instanceId) === request) this.ruleRequests.delete(instanceId);
        }
    }
    revoke(notify = true) {
        const hadSelection = !!this.selected;
        this.generation += 1;
        this.pendingSelection = null;
        this.selected = null;
        clearTimeout(this.recheck);
        this.recheck = null;
        if (hadSelection && notify) this.onRevoke();
        return true;
    }
    setInhibited(reason, active) {
        if (active) {
            this.inhibited.add(reason);
            this.revoke();
        } else {
            this.inhibited.delete(reason);
        }
    }
    async currentCapture({ id, handle, instanceId }) {
        const [sources, windows] = await Promise.all([this.getSources(), this.readWindowInventory({ fresh: true })]);
        const native = windows?.get(handle);
        if (this.instanceId(handle, native) !== instanceId || !['foreground', 'background'].includes(native.status)) return null;
        if (this.inhibited.size || this.isBlocked(instanceId)) return null;
        return sources.find((source) => source.id === id) || null;
    }
    async select(id, instanceId) {
        const handle = captureHandle(id);
        if (!handle || !validInstanceId(instanceId) || this.selected || this.inhibited.size || this.isBlocked(instanceId)) return null;
        const selection = { id, handle, instanceId, used: false };
        this.pendingSelection = selection;
        try {
            const source = this.metadata(await this.currentCapture(selection));
            if (this.pendingSelection !== selection || !source) return null;
            this.selected = selection;
            this.scheduleRecheck();
            return { ...source, instanceId, permission: 'allowed', observationSessionId: randomUUID() };
        } finally {
            if (this.pendingSelection === selection) this.pendingSelection = null;
        }
    }
    async take() {
        const selected = this.selected;
        if (!selected || selected.used || this.inhibited.size || this.isBlocked(selected.instanceId)) return null;
        selected.used = true;
        return this.validateSelection();
    }
    async validateSelection() {
        const selected = this.selected;
        if (!selected) return null;
        const source = await this.currentCapture(selected).catch(() => null);
        if (this.selected !== selected) return null;
        if (!source) this.revoke();
        return source;
    }
    scheduleRecheck() {
        this.recheck = setTimeout(async () => {
            this.recheck = null;
            const selected = this.selected;
            if (await this.validateSelection() && this.selected === selected) this.scheduleRecheck();
        }, RECHECK_INTERVAL_MS);
        this.recheck.unref();
    }
}
module.exports = { CaptureController };
