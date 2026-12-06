const test = require('node:test');
const assert = require('node:assert/strict');
const { trustedSender, tracePayload, motionDefinitions, motionSelection } = require('../ipc-policy.cjs');
const { CaptureController } = require('../capture-controller.cjs');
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

test('capture never defaults, selects exactly one source and permits only one grant', async () => {
    let options;
    const sources = [{ id: 'screen:1:0', name: 'Display' }, { id: 'window:2:0', name: 'Window' }];
    const controller = new CaptureController(async (value) => { options = value; return sources; });
    assert.equal(await controller.take(), null);
    assert.equal((await controller.list()).length, 2);
    assert.deepEqual(options.thumbnailSize, { width: 0, height: 0 });
    assert.equal(controller.selected, null);
    await controller.select('window:2:0');
    assert.equal((await controller.take()).id, 'window:2:0');
    assert.equal(await controller.take(), null);
    await controller.select('screen:1:0');
    assert.equal((await controller.take()).id, 'screen:1:0');
});

test('capture rejects missing sources without falling back', async () => {
    let sources = [{ id: 'screen:1:0', name: 'Display' }];
    const controller = new CaptureController(async () => sources);
    assert.equal(await controller.select('missing'), null);
    await controller.select('screen:1:0');
    sources = [];
    assert.equal(await controller.take(), null);
    assert.equal(controller.selected, null);
});

test('revocation invalidates pending selection and grant', async () => {
    let resolve;
    let pending = true;
    const sources = [{ id: 'window:2:0', name: 'Window' }];
    const controller = new CaptureController(() => pending ? new Promise((done) => { resolve = done; }) : Promise.resolve(sources));
    const selection = controller.select('window:2:0');
    controller.revoke(); resolve(sources);
    assert.equal(await selection, null);
    pending = false; await controller.select('window:2:0');
    pending = true;
    const grant = controller.take();
    controller.revoke(); resolve(sources);
    assert.equal(await grant, null);
});
