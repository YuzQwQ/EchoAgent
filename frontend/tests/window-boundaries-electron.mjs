import { _electron as electron } from "playwright";
import assert from "node:assert/strict";
import path from "node:path";
import fs from "node:fs/promises";

const output = path.resolve("../output/remediation-phase3a");
await fs.mkdir(output, { recursive: true });
const env = { ...process.env, ECHO_DESKTOP_USER_DATA: path.join(output, "profile"), ECHO_SERVER_ADDRESS: "127.0.0.1:19999" };
delete env.ELECTRON_RUN_AS_NODE;
delete env.ECHO_DEV_RENDERER_URL;
const app = await electron.launch({ args: ["."], cwd: process.cwd(), env });
try {
  const main = await app.firstWindow();
  await main.waitForSelector(".daily-view");
  const opened = app.waitForEvent("window");
  await main.evaluate(() => window.echoDesktop.openTraceWindow());
  const tracePage = await opened;
  assert.ok(tracePage);
  await tracePage.waitForSelector(".detached-trace");
  assert.equal(await tracePage.evaluate(() => typeof window.echoDesktop), "undefined", "trace must not expose the main bridge");
  assert.equal(await tracePage.evaluate(() => typeof window.echoTrace.requestTraceClear), "function");
  await main.evaluate(() => window.echoRuntime.client.disconnect());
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
  const attacks = await attacker.evaluate(async () => {
    const results = [];
    for (const action of [() => window.echoDesktop.setShellMode('workbench'),
      () => window.echoDesktop.listCaptureSources(), () => window.echoDesktop.openTraceWindow(),
      () => window.echoDesktop.prepareVisualExecution(), () => window.echoDesktop.selectWorkspaceDirectory()]) {
      try { await action(); results.push('granted'); } catch { results.push('denied'); }
    }
    window.echoDesktop.updateTraceWindow({ events: [{ type: 'trace_event', event: 'forged', message: 'forged' }] });
    window.echoDesktop.closeApp();
    return results;
  });
  assert.deepEqual(attacks, Array(5).fill('denied'));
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

  const ids = await app.evaluate(async ({ BrowserWindow, desktopCapturer }) => {
    const fixtures = [];
    for (const [index, name] of ['Fixture Red', 'Fixture Blue'].entries()) {
      const win = new BrowserWindow({ width: 320, height: 240, x: index * 340, y: 0, show: false, webPreferences: { sandbox: true } });
      await win.loadURL('data:text/html,' + encodeURIComponent(`<html><body style="margin:0"><canvas id="c" width="320" height="240"></canvas><script>let n=0;setInterval(()=>{const c=document.getElementById('c').getContext('2d');c.fillStyle=${index === 0 ? "`rgb(${200+(n++%2)*50},0,0)`" : "`rgb(${(n++%2)*60},0,220)`"};c.fillRect(0,0,320,240)},200)</script></body></html>`));
      win.showInactive();
      fixtures.push({ win, name, id: win.getMediaSourceId() });
    }
    globalThis.__captureFixtures = fixtures;
    // Only controlled windows are enumerated; no real display or user-window capture.
    desktopCapturer.getSources = async (options) => {
      if (options.thumbnailSize.width !== 0 || options.thumbnailSize.height !== 0) throw new Error('Unexpected thumbnails');
      return fixtures.filter((f) => !f.win.isDestroyed()).map(({ id, name }) => ({ id, name }));
    };
    return fixtures.map(({ id }) => id);
  });
  await main.evaluate(() => {
    window.__capturedFrames = [];
    window.echoRuntime.client.sendObserverFrame = (data) => { window.__capturedFrames.push(data); return true; };
    window.dispatchEvent(new Event('echo-select-capture-source'));
  });
  await main.locator('#capture-source option').filter({ hasText: 'Fixture Blue' }).waitFor({ state: 'attached' });
  assert.equal(await main.getByRole('button', { name: '开始观察', exact: true }).isDisabled(), true);
  await main.getByRole('button', { name: '取消', exact: true }).click();
  assert.equal(await main.locator('.capture-indicator').count(), 0);
  await main.evaluate(() => window.dispatchEvent(new Event('echo-select-capture-source')));
  await main.locator('#capture-source').selectOption(ids[1]);
  await main.screenshot({ path: path.join(output, 'source-selector.png') });
  await main.getByRole('button', { name: '开始观察', exact: true }).click();
  try { await main.waitForSelector('.capture-indicator', { timeout: 8000 }); }
  catch (error) { console.log('Capture UI error:', await main.locator('.capture-error').allTextContents()); throw error; }
  assert.match(await main.locator('.capture-indicator').innerText(), /窗口：Fixture Blue/);
  await main.evaluate(() => window.echoRuntime.client.handleMessage(JSON.stringify({
    type: 'warning', service: 'vision', error_type: 'timeout', content: '测试观察告警',
  })));
  await main.locator('.service-notice').waitFor();
  const noticeBounds = await main.locator('.service-notice').boundingBox();
  const captureBounds = await main.locator('.capture-indicator').boundingBox();
  assert.ok(noticeBounds.y >= captureBounds.y + captureBounds.height, 'warning must not obscure capture scope/revocation');
  await main.getByRole('button', { name: '知道了', exact: true }).click();
  await main.waitForFunction(() => window.__capturedFrames.length > 0, null, { timeout: 8000 });
  const pixel = await main.evaluate(async () => {
    const image = new Image(); image.src = window.__capturedFrames.at(-1); await image.decode();
    const canvas = document.createElement('canvas'); canvas.width = image.width; canvas.height = image.height;
    const context = canvas.getContext('2d'); context.drawImage(image, 0, 0);
    return [...context.getImageData(Math.floor(image.width / 2), Math.floor(image.height / 2), 1, 1).data];
  });
  assert.ok(pixel[2] > 180 && pixel[0] < 100 && pixel[1] < 60, `selected frame must be blue: ${pixel}`);
  await main.getByRole('button', { name: '打开工作台', exact: true }).click({ force: true });
  await main.waitForSelector('.workbench-view');
  assert.match(await main.locator('.capture-indicator').innerText(), /Fixture Blue/);
  await main.getByRole('button', { name: '更换来源', exact: true }).click();
  await main.waitForSelector('.capture-indicator', { state: 'detached' });
  await main.locator('#capture-source').selectOption(ids[0]);
  await main.getByRole('button', { name: '开始观察', exact: true }).click();
  await main.waitForSelector('.capture-indicator');
  assert.match(await main.locator('.capture-indicator').innerText(), /窗口：Fixture Red/);
  const beforeRed = await main.evaluate(() => window.__capturedFrames.length);
  await main.waitForFunction((before) => window.__capturedFrames.length > before, beforeRed, { timeout: 8000 });
  const red = await main.evaluate(async () => {
    const image = new Image(); image.src = window.__capturedFrames.at(-1); await image.decode();
    const canvas = document.createElement('canvas'); canvas.width = image.width; canvas.height = image.height;
    const context = canvas.getContext('2d'); context.drawImage(image, 0, 0);
    return [...context.getImageData(Math.floor(image.width / 2), Math.floor(image.height / 2), 1, 1).data];
  });
  assert.ok(red[0] > 180 && red[2] < 70 && red[1] < 70, `changed source must be red: ${red}`);
  await main.screenshot({ path: path.join(output, 'observation-indicator.png') });
  const tracksEnded = await main.evaluate(() => {
    const tracks = window.echoRuntime.observer.stream.getTracks();
    window.echoRuntime.observer.stop();
    return tracks.every((t) => t.readyState === 'ended');
  });
  assert.equal(tracksEnded, true);
  await main.waitForSelector('.capture-indicator', { state: 'detached' });
  const frameCount = await main.evaluate(() => window.__capturedFrames.length);
  await main.waitForTimeout(600);
  assert.equal(await main.evaluate(() => window.__capturedFrames.length), frameCount);
  await main.evaluate(async () => {
    try { const stream = await navigator.mediaDevices.getDisplayMedia({ video: true }); stream.getTracks().forEach((t) => t.stop()); window.__unauthorized = true; }
    catch { window.__unauthorized = false; }
  });
  assert.equal(await main.evaluate(() => window.__unauthorized), false);
  await tracePage.evaluate(() => window.echoTrace.requestTraceClear());
  await tracePage.waitForFunction(() => window.__tracePayload?.events.length === 0, null, { timeout: 1000 });
  console.log('Window/capture Electron checks passed: isolated bridges, sender rejection, trace validation, selected fixture frame and revocation.');
} finally {
  await app.close();
}
