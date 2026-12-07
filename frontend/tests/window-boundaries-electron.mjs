import { _electron as electron } from "playwright";
import assert from "node:assert/strict";
import path from "node:path";
import fs from "node:fs/promises";
import { startObservationBackend, waitForFixture } from "./observation-backend-fixture.mjs";

const bridge = process.argv.includes("--bridge");
const development = process.argv.includes("--dev");
const output = path.resolve("../output/window-inventory");
await fs.mkdir(output, { recursive: true });
const fixtureDirectory = await fs.mkdtemp(path.join(output, "run-"));
const profile = path.join(fixtureDirectory, "profile");
const env = {
  ...process.env,
  ECHO_DESKTOP_USER_DATA: profile,
  ECHO_FORCE_SERVER: "1",
  ECHO_OPEN_DEVTOOLS: "0",
};
delete env.ELECTRON_RUN_AS_NODE;
delete env.ECHO_DEV_RENDERER_URL;
let entry = ".";
if (bridge) {
  entry = path.join(fixtureDirectory, "bridge.cjs");
  await fs.writeFile(entry, `require('electron').app.setPath('userData', ${JSON.stringify(profile)});\nrequire(${JSON.stringify(path.resolve("main_bridge.js"))});\n`);
}
let server;
let app;
let backend;

async function waitForPreviewColor(main, expected) {
  const initialFrames = await main.evaluate(() => (
    window.echoRuntime.observer.video?.getVideoPlaybackQuality().totalVideoFrames ?? 0
  ));
  await main.waitForFunction(({ color, initialFrames }) => {
    const video = window.echoRuntime.observer.video;
    if (!video || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA || !video.videoWidth) return false;
    if (video.getVideoPlaybackQuality().totalVideoFrames <= initialFrames) return false;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const context = canvas.getContext('2d');
    context.drawImage(video, Math.floor(video.videoWidth / 2), Math.floor(video.videoHeight / 2), 1, 1, 0, 0, 1, 1);
    const [red, green, blue] = context.getImageData(0, 0, 1, 1).data;
    return color === 'red' ? red > 180 && green < 70 && blue < 70 : blue > 180 && red < 100 && green < 60;
  }, { color: expected, initialFrames }, { timeout: 8000 });
}

try {
  if (development) {
    const { createServer } = await import("vite");
    server = await createServer({ server: { host: "127.0.0.1", port: 0 } });
    await server.listen();
    env.ECHO_DEV_RENDERER_URL = server.resolvedUrls.local[0];
  }
  backend = await startObservationBackend(fixtureDirectory, env.ECHO_DEV_RENDERER_URL);
  env.ECHO_SERVER_ADDRESS = backend.address;
  env.ECHO_BRIDGE_SERVER = backend.address;
  app = await electron.launch({ args: [entry], cwd: process.cwd(), env });
  const main = await app.firstWindow();
  await main.waitForSelector(".daily-view");
  const opened = app.waitForEvent("window");
  await main.evaluate(() => window.echoDesktop.openTraceWindow());
  const tracePage = await opened;
  assert.ok(tracePage);
  await tracePage.waitForSelector(".detached-trace");
  assert.equal(await tracePage.evaluate(() => typeof window.echoDesktop), "undefined", "trace must not expose the main bridge");
  assert.equal(await tracePage.evaluate(() => typeof window.echoTrace.requestTraceClear), "function");
  await main.waitForFunction(() => window.echoRuntime.client.socket?.readyState === WebSocket.OPEN);
  await tracePage.evaluate(() => {
    window.__tracePayload = null;
    window.echoTrace.onTraceEvents((payload) => { window.__tracePayload = payload; });
  });
  await main.evaluate(() => window.echoDesktop.updateTraceWindow({ events: [{
    type: 'trace_event', event: 'safe_ipc', level: 'info',
    message: 'Bearer synthetic-secret api_key=synthetic-key', password: 'synthetic-password',
  }] }));
  await tracePage.waitForFunction(() => window.__tracePayload?.events?.[0]?.event === 'safe_ipc');
  const snapshot = await tracePage.evaluate(() => JSON.stringify(window.__tracePayload));
  assert.doesNotMatch(snapshot, /synthetic-secret|synthetic-key|synthetic-password/);
  await main.evaluate(() => {
    const event = { type: 'trace_event', event: 'bad', level: 'fatal' };
    window.echoDesktop.updateTraceWindow({ events: [event] });
    window.echoDesktop.updateTraceWindow({ events: Array(1001).fill(event) });
    window.echoDesktop.updateTraceWindow({ events: [{ type: 'trace_event', event: 'huge', message: 'x'.repeat(2_000_000) }] });
  });
  await tracePage.waitForTimeout(100);
  assert.equal(await tracePage.evaluate(() => JSON.stringify(window.__tracePayload)), snapshot);

  // Create an attacker with the main preload and same URL; identity must still fail.
  const attackerOpened = app.waitForEvent('window');
  await app.evaluate(async ({ BrowserWindow }, preload) => {
    const trusted = BrowserWindow.getAllWindows().find((win) => win.webContents.getURL().includes('/index.html'));
    const attacker = new BrowserWindow({ show: false, webPreferences: {
      preload, contextIsolation: true, nodeIntegration: false, sandbox: true,
    } });
    globalThis.__boundaryAttacker = attacker;
    await attacker.loadURL(trusted.webContents.getURL());
  }, path.resolve('preload.js'));
  const attacker = await attackerOpened;
  await attacker.waitForSelector('.daily-view', { state: 'attached' });
  assert.equal(await attacker.evaluate(() => typeof window.echoDesktop.setShellMode), 'function');
  assert.equal(await attacker.evaluate(() => typeof window.echoDesktop.setCaptureSourceBlocked), 'function');
  const attacks = await attacker.evaluate(async () => {
    const results = [];
    for (const action of [() => window.echoDesktop.setShellMode('workbench'),
      () => window.echoDesktop.listCaptureSources(), () => window.echoDesktop.openTraceWindow(),
      () => window.echoDesktop.prepareVisualExecution(), () => window.echoDesktop.selectWorkspaceDirectory(),
      () => window.echoDesktop.selectCaptureSource('window:0:0', 'fixture-instance'),
      () => window.echoDesktop.setCaptureSourceBlocked('window:0:0', 'fixture-instance', true)]) {
      try { await action(); results.push('granted'); } catch { results.push('denied'); }
    }
    window.echoDesktop.updateTraceWindow({ events: [{ type: 'trace_event', event: 'forged', message: 'forged' }] });
    window.echoDesktop.closeApp();
    return results;
  });
  assert.deepEqual(attacks, Array(7).fill('denied'));
  await tracePage.waitForTimeout(100);
  assert.equal(await tracePage.evaluate(() => JSON.stringify(window.__tracePayload)), snapshot);
  assert.equal(main.isClosed(), false);
  await app.evaluate(() => globalThis.__boundaryAttacker.destroy());
  console.log('IPC identity and trace payload checks passed.');

  const motionOpened = app.waitForEvent('window');
  await main.evaluate(() => {
    window.__motions = [];
    window.echoDesktop.onPlayMotion((value) => window.__motions.push(value));
    window.echoDesktop.openMotionWindow({ Idle: [{ File: 'fixture.motion3.json' }] });
  });
  const motion = await motionOpened;
  await motion.waitForSelector('.motion-item');
  assert.equal(await motion.evaluate(() => typeof window.echoDesktop), 'undefined');
  await motion.locator('.motion-item').click();
  await main.waitForFunction(() => window.__motions.length === 1);
  await motion.evaluate(() => window.echoMotion.triggerMotion({ group: 'Idle', index: 999 }));
  await main.waitForTimeout(100);
  assert.equal(await main.evaluate(() => window.__motions.length), 1);
  assert.equal(await tracePage.evaluate(async () => {
    try { const stream = await navigator.mediaDevices.getUserMedia({ video: true }); stream.getTracks().forEach((t) => t.stop()); return 'granted'; }
    catch { return 'denied'; }
  }), 'denied');
  console.log('Motion and auxiliary media checks passed.');

  const [redId, staleId] = await app.evaluate(async ({ BrowserWindow, desktopCapturer }) => {
    const fixtures = [];
    globalThis.__addCaptureFixture = async (color) => {
      const win = new BrowserWindow({ width: 320, height: 240, x: color === 'red' ? 0 : 340, y: 0, show: false, webPreferences: { sandbox: true, backgroundThrottling: false } });
      const paint = color === 'red' ? "`rgb(${200+(n++%2)*50},0,0)`" : "`rgb(${(n++%2)*60},0,220)`";
      await win.loadURL('data:text/html,' + encodeURIComponent(`<html><head><title>Fixture Preview</title></head><body style="margin:0"><canvas id="c" width="320" height="240"></canvas><script>let n=0;setInterval(()=>{const c=document.getElementById('c').getContext('2d');c.fillStyle=${paint};c.fillRect(0,0,320,240)},200)</script></body></html>`));
      win.showInactive();
      const id = win.getMediaSourceId();
      fixtures.push({ win, name: 'Fixture Preview', id });
      return id;
    };
    globalThis.__captureFixtureWindow = (id) => fixtures.find(
      (fixture) => fixture.id === id && !fixture.win.isDestroyed(),
    ).win;
    // Grantable sources are limited to the paint fixtures, even when local native metadata also lists other windows.
    desktopCapturer.getSources = async (options) => {
      if (options.thumbnailSize.width !== 0 || options.thumbnailSize.height !== 0) throw new Error('Unexpected thumbnails');
      return fixtures.filter((f) => !f.win.isDestroyed()).map(({ id, name }) => ({ id, name }));
    };
    return [await globalThis.__addCaptureFixture('red'), await globalThis.__addCaptureFixture('blue')];
  });
  await main.evaluate(() => {
    window.__inventoryMediaRequests = 0;
    window.__outboundObservation = [];
    window.__stoppedObservations = 0;
    const capture = navigator.mediaDevices.getDisplayMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getDisplayMedia = (options) => {
      window.__inventoryMediaRequests++;
      return capture(options);
    };
    const send = WebSocket.prototype.send;
    WebSocket.prototype.send = function (data) {
      if (typeof data === 'string') {
        const packet = JSON.parse(data);
        if (packet.type?.startsWith('observer_')) window.__outboundObservation.push({ type: packet.type, keys: Object.keys(packet).sort() });
      }
      return send.call(this, data);
    };
    window.echoRuntime.client.socket.addEventListener('message', ({ data }) => {
      if (JSON.parse(data).type === 'observer_stopped') window.__stoppedObservations++;
    });
    window.dispatchEvent(new Event('echo-select-capture-source'));
  });
  const option = (id) => main.locator(`#capture-source option[value=${JSON.stringify(id)}]`);
  const source = (id) => main.evaluate(async (sourceId) => (
    (await window.echoDesktop.listCaptureSources()).find((item) => item.id === sourceId)
  ), id);
  const selection = main.locator('#capture-source');
  const start = main.getByRole('button', { name: '开始观察', exact: true });
  const refresh = main.getByRole('button', { name: '刷新', exact: true });
  const cancel = main.getByRole('button', { name: '取消', exact: true });
  const indicator = main.locator('.capture-indicator');
  const permission = main.locator('#capture-permission-toggle');
  await option(staleId).waitFor({ state: 'attached' });
  assert.notEqual(await option(redId).textContent(), await option(staleId).textContent());
  assert.equal(await start.isDisabled(), true);
  const initialFixture = await source(staleId);
  assert.ok(initialFixture?.instanceId, `owned fixture must have a native instance (${initialFixture?.status}; ${initialFixture?.appName || 'no app name'})`);
  await selection.selectOption(staleId);
  await app.evaluate((_, id) => globalThis.__captureFixtureWindow(id).destroy(), staleId);
  await refresh.click();
  await option(staleId).waitFor({ state: 'detached' });
  assert.equal(await selection.inputValue(), '');
  assert.equal(await start.isDisabled(), true);
  const blueId = await app.evaluate(() => globalThis.__addCaptureFixture('blue'));
  await option(blueId).waitFor({ state: 'attached', timeout: 12000 });
  assert.equal(await selection.inputValue(), '');
  await cancel.click();
  assert.equal(await indicator.count(), 0);
  assert.equal(await main.evaluate(() => window.__inventoryMediaRequests), 0);
  assert.equal(backend.frames.length, 0);
  for (const packet of await main.evaluate(() => window.__outboundObservation)) {
    assert.deepEqual(packet, { type: 'observer_capabilities', keys: ['request_id', 'type', 'version'] });
  }
  await app.evaluate((_, id) => globalThis.__captureFixtureWindow(id).focus(), redId);
  await main.waitForFunction(async (id) => (await window.echoDesktop.listCaptureSources()).some((source) => source.id === id && source.status === 'foreground'), redId, { timeout: 10000, polling: 400 });
  await app.evaluate((_, id) => globalThis.__captureFixtureWindow(id).minimize(), blueId);
  await main.waitForFunction(async (id) => (await window.echoDesktop.listCaptureSources()).some((source) => source.id === id && source.status === 'minimized'), blueId, { timeout: 10000, polling: 400 });
  await app.evaluate((_, id) => globalThis.__captureFixtureWindow(id).restore(), blueId);
  console.log('Local inventory checks passed: same-title candidates, closed and new windows, foreground, minimized, and no media requests.');

  const blue = await source(blueId);
  const red = await source(redId);
  assert.ok(red?.instanceId && blue?.instanceId && red.instanceId !== blue.instanceId);
  assert.deepEqual([red.permission, blue.permission], ['unapproved', 'unapproved']);
  await main.evaluate(() => window.dispatchEvent(new Event('echo-select-capture-source')));
  await selection.selectOption(blueId);
  await permission.click();
  await main.getByRole('button', { name: '解除禁止', exact: true }).waitFor();
  assert.equal(await start.isDisabled(), true);
  assert.equal((await source(blueId)).permission, 'blocked');
  assert.equal(await main.evaluate(
    ({ id, instanceId }) => window.echoDesktop.selectCaptureSource(id, instanceId), blue,
  ), null);
  assert.equal(await main.evaluate(() => window.__inventoryMediaRequests), 0);
  assert.equal(await indicator.count(), 0);

  await selection.selectOption(redId);
  await main.locator('#capture-vision-destination').filter({ hasText: backend.destination }).waitFor();
  await start.click();
  try { await indicator.waitFor({ timeout: 8000 }); }
  catch (error) { console.log('Capture UI error:', await main.locator('.capture-error').allTextContents()); throw error; }
  assert.match(await indicator.innerText(), /窗口：Fixture Preview/);
  assert.equal((await source(redId)).permission, 'allowed');
  await waitForPreviewColor(main, 'red');
  await main.getByText('Approved fixture result', { exact: true }).waitFor();
  await main.evaluate(() => { window.__fixturePreviewStream = window.echoRuntime.observer.stream; });
  const existingRequests = await main.evaluate(() => window.__inventoryMediaRequests);
  assert.equal(existingRequests, 1);
  await main.evaluate(() => window.echoRuntime.client.handleMessage(JSON.stringify({
    type: 'warning', service: 'vision', error_type: 'timeout', content: '测试观察告警',
  })));
  await main.locator('.service-notice').waitFor();
  const noticeBounds = await main.locator('.service-notice').boundingBox();
  const captureBounds = await indicator.boundingBox();
  assert.ok(noticeBounds.y >= captureBounds.y + captureBounds.height, 'warning must not obscure capture scope/revocation');
  await main.getByRole('button', { name: '知道了', exact: true }).click();
  await app.evaluate((_, { redId, blueId }) => {
    const blocked = globalThis.__captureFixtureWindow(blueId);
    const allowed = globalThis.__captureFixtureWindow(redId);
    blocked.setBounds(allowed.getBounds());
    blocked.setAlwaysOnTop(true);
    blocked.focus();
  }, { redId, blueId });
  await main.waitForFunction(async (id) => (await window.echoDesktop.listCaptureSources()).some(
    (item) => item.id === id && item.status === 'foreground' && item.permission === 'blocked',
  ), blueId, { timeout: 10000, polling: 400 });
  await waitForPreviewColor(main, 'red');
  const beforeCoveredFrame = backend.frames.length;
  await waitForFixture(() => backend.frames.length > beforeCoveredFrame, 'The approved window should still send a frame when covered');
  const allRed = await main.evaluate(async (frames) => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext('2d');
    for (const frame of frames) {
      const image = new Image();
      image.src = frame;
      await image.decode();
      ctx.drawImage(image, Math.floor(image.width / 2), Math.floor(image.height / 2), 1, 1, 0, 0, 1, 1);
      const [red, green, blue] = ctx.getImageData(0, 0, 1, 1).data;
      if (!(red > 180 && green < 70 && blue < 70)) return false;
    }
    return frames.length > 0;
  }, backend.frames.slice());
  assert.equal(allRed, true, 'The blocked blue window must not reach the vision destination');
  await app.evaluate((_, id) => {
    const blocked = globalThis.__captureFixtureWindow(id);
    blocked.setAlwaysOnTop(false);
    blocked.setPosition(340, 0);
  }, blueId);
  await main.getByRole('button', { name: '打开工作台', exact: true }).click({ force: true });
  await main.waitForSelector('.workbench-view');
  assert.match(await indicator.innerText(), /Fixture Preview/);
  const inventory = main.getByRole('button', { name: '窗口清单', exact: true });
  await inventory.click();
  await option(redId).waitFor({ state: 'attached' });
  await refresh.click();
  await selection.selectOption(blueId);
  assert.equal(await start.isDisabled(), true);
  await permission.click();
  await main.getByRole('button', { name: '禁止观察', exact: true }).waitFor();
  assert.equal((await source(blueId)).permission, 'unapproved');
  await cancel.click();
  assert.equal(await main.evaluate(() => window.__inventoryMediaRequests), existingRequests);
  assert.equal(await main.evaluate(() => window.echoRuntime.observer.stream === window.__fixturePreviewStream), true);
  await waitForPreviewColor(main, 'red');

  const held = backend.holdNextFrame();
  let received = false;
  held.arrived.then(() => { received = true; });
  await waitForFixture(() => received, 'Fixture did not receive the frame to hold');
  const priorStops = await main.evaluate(() => window.__stoppedObservations);
  await app.evaluate((_, id) => globalThis.__captureFixtureWindow(id).minimize(), redId);
  await indicator.waitFor({ state: 'detached', timeout: 12000 });
  assert.equal(await main.evaluate(() => window.__fixturePreviewStream.getVideoTracks().every(
    (track) => track.readyState === 'ended',
  )), true);
  await main.waitForFunction((count) => window.__stoppedObservations > count, priorStops);
  held.release();
  await main.waitForTimeout(400);
  assert.equal(await main.getByText('Late fixture result', { exact: true }).count(), 0);
  await app.evaluate((_, id) => globalThis.__captureFixtureWindow(id).restore(), redId);
  await main.waitForFunction(async (id) => (await window.echoDesktop.listCaptureSources()).some(
    (item) => item.id === id && item.status !== 'minimized' && item.permission === 'unapproved',
  ), redId, { timeout: 10000, polling: 400 });
  assert.equal(await main.evaluate(() => window.__inventoryMediaRequests), existingRequests);

  await inventory.click();
  await selection.selectOption(blueId);
  await start.click();
  await indicator.waitFor();
  await waitForPreviewColor(main, 'blue');
  await main.evaluate(() => { window.__fixturePreviewStream = window.echoRuntime.observer.stream; });
  await app.evaluate((_, id) => globalThis.__captureFixtureWindow(id).destroy(), blueId);
  await indicator.waitFor({ state: 'detached', timeout: 12000 });
  assert.equal(await main.evaluate(() => window.__fixturePreviewStream.getVideoTracks().every(
    (track) => track.readyState === 'ended',
  )), true);
  const replacementId = await app.evaluate(() => globalThis.__addCaptureFixture('blue'));
  await inventory.click();
  await option(replacementId).waitFor({ state: 'attached', timeout: 12000 });
  const replacement = await source(replacementId);
  assert.equal(replacement.permission, 'unapproved');
  assert.notEqual(replacement.instanceId, blue.instanceId);
  const grant = await main.evaluate(async ({ replacement, oldInstanceId }) => {
    const { id, instanceId } = replacement;
    const stale = await window.echoDesktop.selectCaptureSource(id, oldInstanceId);
    const current = await window.echoDesktop.selectCaptureSource(id, instanceId);
    await window.echoDesktop.revokeCaptureSource();
    return { stale, current };
  }, { replacement, oldInstanceId: blue.instanceId });
  assert.equal(grant.stale, null);
  assert.equal(grant.current?.instanceId, replacement.instanceId);
  assert.equal(grant.current?.permission, 'allowed');
  assert.match(grant.current?.observationSessionId, /^[0-9a-f-]{36}$/);
  assert.equal(await main.evaluate(() => window.__inventoryMediaRequests), existingRequests + 1);
  await selection.selectOption(replacementId);
  await start.click();
  await indicator.waitFor();
  await waitForPreviewColor(main, 'blue');
  await main.evaluate(() => { window.__fixturePreviewStream = window.echoRuntime.observer.stream; });
  await app.evaluate(({ powerMonitor }) => { powerMonitor.emit('lock-screen'); });
  await indicator.waitFor({ state: 'detached' });
  assert.equal(await main.evaluate(() => window.__fixturePreviewStream.getVideoTracks().every(
    (track) => track.readyState === 'ended',
  )), true);
  assert.equal(await main.evaluate(
    ({ id, instanceId }) => window.echoDesktop.selectCaptureSource(id, instanceId), replacement,
  ), null);
  await app.evaluate(({ powerMonitor }) => { powerMonitor.emit('unlock-screen'); });
  assert.equal((await source(replacementId)).permission, 'unapproved');
  assert.equal(await main.evaluate(() => window.__inventoryMediaRequests), existingRequests + 2);
  await main.evaluate(async () => {
    try { const stream = await navigator.mediaDevices.getDisplayMedia({ video: true }); stream.getTracks().forEach((t) => t.stop()); window.__unauthorized = true; }
    catch { window.__unauthorized = false; }
  });
  assert.equal(await main.evaluate(() => window.__unauthorized), false);
  const outboundFrames = await main.evaluate(() => window.__outboundObservation.filter((value) => value.type === 'observer_frame'));
  assert.ok(outboundFrames.length > 0);
  assert.ok(outboundFrames.every(({ keys }) => keys.join(',') === 'content,session_id,type,version'));
  await tracePage.evaluate(() => window.echoTrace.requestTraceClear());
  await tracePage.waitForFunction(() => window.__tracePayload?.events.length === 0, null, { timeout: 1000 });
  console.log(`Scoped observation checks passed (${bridge ? 'Bridge' : 'desktop'}, ${development ? 'development renderer' : 'built renderer'}): configured destination, approved window frames, blocked-window isolation, and revocation during analysis.`);
} finally {
  await app?.close();
  await backend?.close();
  await server?.close();
}
