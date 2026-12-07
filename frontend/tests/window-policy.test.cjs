const test = require('node:test');
const assert = require('node:assert/strict');
const { trustedSender, tracePayload, motionDefinitions, motionSelection } = require('../ipc-policy.cjs');
const { CaptureController } = require('../capture-controller.cjs');
const { createWindowInventoryReader } = require('../windows-window-inventory.cjs');
const event = () => ({ type: 'trace_event', event: 'fixture', level: 'info', message: 'readable' });

test('sender binds window, live main frame and exact page, including development path', () => {
    const frame = { url: 'http://127.0.0.1:5173/index.html?mode=desktop' };
    const window = { isDestroyed: () => false, webContents: { isDestroyed: () => false, mainFrame: frame } };
    const valid = { sender: window.webContents, senderFrame: frame };
    const url = 'http://127.0.0.1:5173/index.html';
    assert.equal(trustedSender(valid, window, url), true);
    for (const bad of [{ ...valid, sender: {} }, { ...valid, senderFrame: { ...frame } }, { ...valid, senderFrame: null }]) {
        assert.equal(trustedSender(bad, window, url), false);
    }
    frame.url = 'http://127.0.0.1:5173/trace-window.html';
    assert.equal(trustedSender(valid, window, url), false);
    frame.url = 'https://attacker.invalid/index.html';
    assert.equal(trustedSender(valid, window, url), false);
    window.isDestroyed = () => true;
    assert.equal(trustedSender(valid, window, url), false);
});

test('trace permits safe snapshots and redacts fields and free text again', () => {
    const value = tracePayload({ events: [{ ...event(), message: 'Bearer private-value api_key=other-value', password: 'secret-value' }] });
    assert.ok(value);
    assert.equal(value.events[0].password, '[REDACTED]');
    assert.doesNotMatch(JSON.stringify(value), /private-value|other-value|secret-value/);
    assert.equal(tracePayload({ events: [] }).events.length, 0);
    assert.equal(tracePayload({ events: [{ ...event(), message: 'api_key=[REDACTED]' }] }).events[0].message, 'api_key=[REDACTED]');
});

test('trace rejects wrong shape, levels, count, depth, bytes, cycles and non-JSON', () => {
    const cycle = event(); cycle.self = cycle;
    let deep = {}; for (let i = 0; i < 10; i++) deep = { nested: deep };
    for (const payload of [null, [], { events: [{}] }, { events: [{ ...event(), message: {} }] }, { events: [{ ...event(), level: 'fatal' }] },
        { events: Array.from({ length: 1001 }, event) }, { events: [cycle] }, { events: [{ ...event(), deep }] },
        { events: [{ ...event(), unsafe: 1n }] }, { events: Array.from({ length: 500 }, () => ({ ...event(), message: 'x'.repeat(3000) })) }]) {
        assert.equal(tracePayload(payload), null);
    }
});

test('motion definitions and selection bound the allowed group and index', () => {
    const definitions = motionDefinitions({ Idle: [{ File: 'idle.motion3.json', Ignored: 'extra' }] });
    assert.deepEqual(motionSelection({ group: 'Idle', index: 0 }, definitions), { group: 'Idle', index: 0 });
    for (const value of [{ group: 'Other', index: 0 }, { group: 'Idle', index: -1 }, { group: 'Idle', index: 1 }, { group: 'Idle', index: .5 }]) {
        assert.equal(motionSelection(value, definitions), null);
    }
    assert.equal(motionDefinitions({ Idle: Array(129).fill({ File: 'x' }) }), null);
    assert.equal(motionDefinitions({ Idle: [{}] }), null);
});

const nativeWindow = (identity, status = 'background', title = '') => ({ identity, status, title });

test('capture never defaults, grants one verified window once and rejects display capture', async () => {
    let options;
    const sources = [
        { id: 'screen:1:0', name: 'Display' },
        { id: 'window:2:2', name: 'Same title' },
        { id: 'window:3:0', name: 'Same title' },
    ];
    const windows = new Map([['2', nativeWindow('11:31:101')], ['3', nativeWindow('11:32:101')]]);
    const controller = new CaptureController(async (value) => { options = value; return sources; }, undefined, async () => windows);
    assert.equal(await controller.take(), null);
    const [first, second] = await controller.list();
    assert.deepEqual(options.types, ['window']);
    assert.deepEqual(options.thumbnailSize, { width: 0, height: 0 });
    assert.equal(controller.selected, null);
    assert.equal(first.permission, 'unapproved');
    assert.notEqual(first.instanceId, second.instanceId);
    assert.equal(await controller.select('screen:1:0', first.instanceId), null);
    assert.equal(await controller.select(first.id, second.instanceId), null);
    assert.equal(await controller.select('window:2:1', first.instanceId), null);
    const granted = await controller.select(first.id, first.instanceId);
    assert.equal(granted.permission, 'allowed');
    assert.match(granted.observationSessionId, /^[0-9a-f-]{36}$/);
    assert.equal(await controller.select(first.id, first.instanceId), null);
    assert.equal(await controller.select(second.id, second.instanceId), null);
    assert.equal((await controller.take()).id, first.id);
    assert.equal(await controller.take(), null);
    controller.revoke();
    const next = await controller.select(second.id, second.instanceId);
    assert.notEqual(next.observationSessionId, granted.observationSessionId);
    controller.revoke();
});

test('capture inventory matches exact window handles and keeps unmatched native rows display-only', async () => {
    const sources = [
        { id: 'screen:1:0', name: 'Display' },
        { id: 'window:21:0', name: 'Same title' },
        { id: 'window:12:1', name: 'Same title' },
        { id: 'window:31:0', name: 'Closed since enumeration' },
        { id: 'window:opaque:0', name: 'Unknown handle' },
    ];
    const windows = new Map([
        ['12', { status: 'background', title: 'Different title from Electron', appName: 'App A', identity: '11:31:101' }],
        ['21', { status: 'foreground', title: 'Same title', appName: 'App B' }],
        ['33', { status: 'minimized', title: 'Minimized window', appName: 'App C', identity: '12:32:102' }],
        ['34', { status: 'background', title: 'Unavailable window' }],
        ['35', { status: 'background', title: '' }],
    ]);
    const controller = new CaptureController(async () => sources, undefined, async () => windows);
    const entries = await controller.list();
    assert.deepEqual(entries.map(({ instanceId, ...metadata }) => metadata), [
        { id: 'window:21:0', name: 'Same title', kind: 'window', status: 'foreground', appName: 'App B', permission: 'unapproved' },
        { id: 'window:12:1', name: 'Same title', kind: 'window', status: 'background', appName: 'App A', permission: 'unapproved' },
        { id: 'window:31:0', name: 'Closed since enumeration', kind: 'window', status: 'unavailable', permission: 'unapproved' },
        { id: 'window:opaque:0', name: 'Unknown handle', kind: 'window', status: 'unknown', permission: 'unapproved' },
        { id: 'local-window:33', name: 'Minimized window', kind: 'window', status: 'minimized', appName: 'App C', permission: 'unapproved' },
        { id: 'local-window:34', name: 'Unavailable window', kind: 'window', status: 'unavailable', permission: 'unapproved' },
    ]);
    const minimized = entries.find((entry) => entry.id === 'local-window:33');
    assert.equal(await controller.select(minimized.id, minimized.instanceId), null);
    assert.equal(await controller.setBlocked(minimized.id, minimized.instanceId, true), true);
    assert.equal((await controller.list()).find((entry) => entry.id === minimized.id).permission, 'blocked');
    assert.equal(await controller.take(), null);
});

test('capture inventory preserves rows but cannot grant on unresolved native identity', async () => {
    const read = createWindowInventoryReader(async () => { throw new Error('test failure'); });
    const sources = [{ id: 'window:12:1', name: 'Window' }];
    const controller = new CaptureController(async () => sources, undefined, read);
    assert.deepEqual(await controller.list(), [
        { id: 'window:12:1', name: 'Window', kind: 'window', status: 'unknown', permission: 'unapproved' },
    ]);
    assert.equal(await controller.select('window:12:1'), null);
    assert.equal(await controller.select('window:12:1', 'a'.repeat(64)), null);
    assert.equal(await controller.take(), null);
});

test('native inventory shares an in-flight read, bounds metadata and tolerates malformed output', async () => {
    let finish;
    let reads = 0;
    const read = createWindowInventoryReader(() => {
        reads++;
        return new Promise((resolve) => { finish = resolve; });
    });
    const first = read();
    assert.equal(first, read());
    await Promise.resolve();
    assert.equal(reads, 1);
    finish(JSON.stringify([
        { handle: '12', title: ' x'.repeat(200), status: 'foreground', appName: 'App\nName', processId: 42, threadId: 16, processStart: '123' },
        { handle: '13', title: 'Bad status', status: 'other' },
        { handle: '1\n2', title: 'Bad handle', status: 'background' },
        null,
    ]));
    const result = await first;
    assert.equal(result.size, 1);
    assert.equal(result.get('12').title.length, 160);
    assert.equal(result.get('12').appName, 'App Name');
    assert.equal(result.get('12').identity, '42:16:123');
    const retry = read();
    await Promise.resolve();
    assert.equal(reads, 2);
    finish('not JSON');
    assert.equal(await retry, null);
});

test('a fresh native check waits for a read started after the current one', async () => {
    let startFollowup;
    const followup = new Promise((resolve) => { startFollowup = resolve; });
    let finishFirst;
    let finishSecond;
    let reads = 0;
    const read = createWindowInventoryReader(() => {
        reads++;
        return new Promise((resolve) => {
            if (reads === 1) finishFirst = resolve;
            else {
                finishSecond = resolve;
                startFollowup();
            }
        });
    });
    const first = read();
    const fresh = read({ fresh: true });
    assert.equal(fresh, read({ fresh: true }));
    await Promise.resolve();
    assert.equal(reads, 1);
    finishFirst('[]');
    await followup;
    assert.equal(reads, 2);
    finishSecond('[{"handle":"42","status":"foreground"}]');
    assert.equal((await first).size, 0);
    assert.equal((await fresh).get('42').status, 'foreground');
});

test('revocation invalidates pending selection and grant', async () => {
    let resolve;
    let pending = false;
    const sources = [{ id: 'window:2:0', name: 'Window' }];
    const windows = new Map([['2', nativeWindow('11:31:101')]]);
    const controller = new CaptureController(
        () => pending ? new Promise((done) => { resolve = done; }) : Promise.resolve(sources),
        undefined,
        async () => windows,
    );
    const [window] = await controller.list();
    pending = true;
    const selection = controller.select(window.id, window.instanceId);
    controller.revoke(); resolve(sources);
    assert.equal(await selection, null);
    pending = false;
    assert.ok(await controller.select(window.id, window.instanceId));
    pending = true;
    const grant = controller.take();
    controller.revoke(); resolve(sources);
    assert.equal(await grant, null);
});

test('blocking an allowed window revokes immediately and unblocking requires a new allowance', async () => {
    const sources = [{ id: 'window:2:0', name: 'Window' }];
    const windows = new Map([['2', nativeWindow('11:31:101')]]);
    let resolve;
    let pending = false;
    let revocations = 0;
    const controller = new CaptureController(async () => sources, () => { revocations++; },
        () => pending ? new Promise((done) => { resolve = done; }) : Promise.resolve(windows));
    const [window] = await controller.list();
    assert.ok(await controller.select(window.id, window.instanceId));
    pending = true;
    const blocked = controller.setBlocked(window.id, window.instanceId, true);
    assert.equal(revocations, 1);
    assert.equal(await controller.take(), null);
    pending = false;
    resolve(windows);
    assert.equal(await blocked, true);
    assert.equal((await controller.list())[0].permission, 'blocked');
    assert.equal(await controller.select(window.id, window.instanceId), null);
    assert.equal(await controller.setBlocked(window.id, window.instanceId, false), true);
    assert.equal((await controller.list())[0].permission, 'unapproved');
    assert.equal(await controller.take(), null);
});

test('a new native instance with the same handle and title needs new permission', async () => {
    const sources = [{ id: 'window:2:0', name: 'Window' }];
    const windows = new Map([['2', nativeWindow('11:31:101')]]);
    const controller = new CaptureController(async () => sources, undefined, async () => windows);
    const [previous] = await controller.list();
    assert.ok(await controller.select(previous.id, previous.instanceId));
    windows.set('2', nativeWindow('11:31:102'));
    assert.equal(await controller.take(), null);
    assert.equal(await controller.select(previous.id, previous.instanceId), null);
    assert.equal(await controller.setBlocked(previous.id, previous.instanceId, true), false);
    const [current] = await controller.list();
    assert.notEqual(previous.instanceId, current.instanceId);
    assert.equal(current.permission, 'unapproved');
});

test('selection survives foreground changes and ends on minimize, disappearance or system inhibition', async () => {
    const source = { id: 'window:2:0', name: 'Window' };
    let sources = [source];
    const windows = new Map([['2', nativeWindow('11:31:101', 'foreground')]]);
    let revocations = 0;
    const controller = new CaptureController(async () => sources, () => { revocations++; }, async () => windows);
    const [window] = await controller.list();
    assert.ok(await controller.select(window.id, window.instanceId));
    windows.set('2', nativeWindow('11:31:101'));
    assert.equal((await controller.validateSelection()).id, window.id);
    assert.equal(revocations, 0);
    windows.set('2', nativeWindow('11:31:101', 'minimized'));
    assert.equal(await controller.validateSelection(), null);
    assert.equal(await controller.select(window.id, window.instanceId), null);
    assert.equal(revocations, 1);
    windows.set('2', nativeWindow('11:31:101'));
    assert.ok(await controller.select(window.id, window.instanceId));
    sources = [];
    assert.equal(await controller.validateSelection(), null);
    assert.equal(revocations, 2);
    sources = [source];
    assert.ok(await controller.select(window.id, window.instanceId));
    controller.setInhibited('locked', true);
    controller.setInhibited('suspended', true);
    controller.setInhibited('suspended', false);
    assert.equal(await controller.select(window.id, window.instanceId), null);
    assert.equal(revocations, 3);
    controller.setInhibited('locked', false);
    assert.equal(await controller.take(), null);
    assert.ok(await controller.select(window.id, window.instanceId));
    controller.revoke();
});
