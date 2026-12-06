import { _electron as electron, chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { prepareRuntime } = require("../../scripts/start-launcher.cjs");
const { isPortFree } = require("../launcher/controller");
const root = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../..",
);
const output = path.join(root, "output/launcher-smoke");
await fs.mkdir(output, { recursive: true });
const apiPort = 19080;
const vitePort = 19173;
const debugPort = 19222;
for (const port of [apiPort, vitePort, debugPort])
  assert.ok(await isPortFree(port), `test port ${port} must be free`);
const env = {
  ...process.env,
  ECHO_NODE: process.execPath,
  ECHO_PYTHON: path.join(root, ".venv/Scripts/python.exe"),
  ECHO_LAUNCHER_API_PORT: String(apiPort),
  ECHO_LAUNCHER_VITE_PORT: String(vitePort),
  ECHO_DESKTOP_DEBUG_PORT: String(debugPort),
  ECHO_LAUNCHER_USER_DATA: path.join(output, "launcher-profile"),
  ECHO_DESKTOP_USER_DATA: path.join(output, "desktop-profile"),
};
delete env.ELECTRON_RUN_AS_NODE;
const app = await electron.launch({
  executablePath: prepareRuntime(root),
  args: [path.join(root, "frontend/launcher/main.js")],
  cwd: os.tmpdir(),
  env,
  timeout: 30000,
});
let business = null;
const page = await app.firstWindow();
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const invoke = (action, mode) =>
  page.evaluate(([a, m]) => window.echoLauncher.invoke(a, m), [action, mode]);
const snapshot = async () => (await invoke("snapshot")).state;
async function waitUntil(predicate, timeout = 60000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (await predicate()) return;
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  throw new Error("Timed out waiting for launcher state");
}
async function start(mode) {
  await page.locator(`[data-mode="${mode}"]`).click();
  await page.locator("#start").click();
  await waitUntil(async () => {
    const state = await snapshot();
    return (
      !state.busy &&
      (state.services.desktop.status === "running" || Boolean(state.error))
    );
  });
  const data = await invoke("snapshot");
  assert.equal(data.state.error, "", JSON.stringify(data.logs.slice(-20)));
  assert.equal(data.state.services.backend.status, "running");
  assert.equal(data.state.services.desktop.status, "running");
  business = await chromium.connectOverCDP(`http://127.0.0.1:${debugPort}`);
  const desktop = business
    .contexts()[0]
    .pages()
    .find((candidate) => candidate.url().includes("index.html"));
  assert.ok(desktop, "business renderer is available");
  await desktop.locator(".daily-view").waitFor({ timeout: 15000 });
  await desktop.waitForFunction(
    () => window.echoRuntime?.client?.socket?.readyState === 1,
    null,
    { timeout: 15000 },
  );
  assert.equal(
    await desktop.evaluate(() => typeof window.echoDesktop.setShellMode),
    "function",
  );
  assert.equal(
    new URL(desktop.url()).searchParams.get("server"),
    `http://127.0.0.1:${apiPort}`,
  );
  // The business window can cover/minimize the controller during restart.
  // Bring only our test controller forward before collecting visual evidence.
  await app.evaluate(({ BrowserWindow }) => {
    const controllerWindow = BrowserWindow.getAllWindows()[0];
    if (controllerWindow.isMinimized()) controllerWindow.restore();
    controllerWindow.show();
    controllerWindow.focus();
  });
  await page.screenshot({ path: path.join(output, `${mode}.png`) });
  console.log(`${mode}: backend, renderer, preload and WebSocket ready`);
  return desktop;
}

try {
  await page.locator("h1").waitFor();
  assert.equal(
    (await snapshot()).root,
    root,
    "launching from another working directory locates the project",
  );
  assert.equal(await page.evaluate(() => typeof window.require), "undefined");
  assert.equal((await invoke("check")).ok, true);
  await page.screenshot({ path: path.join(output, "idle.png") });

  let desktop = await start("development");
  assert.ok(desktop.url().startsWith(`http://127.0.0.1:${vitePort}`));
  assert.equal((await snapshot()).services.vite.status, "running");
  const traceOpened = business.contexts()[0].waitForEvent("page");
  assert.equal(
    await desktop.evaluate(() => window.echoDesktop.openTraceWindow()),
    true,
  );
  const tracePage = await traceOpened;
  await tracePage.locator(".detached-trace").waitFor();
  assert.ok(
    tracePage
      .url()
      .startsWith(`http://127.0.0.1:${vitePort}/trace-window.html`),
  );
  await tracePage.close();
  await desktop.evaluate(() => {
    window.__echoHmrProof = "same-renderer";
  });
  const vueFile = path.join(
    root,
    "frontend/src/components/daily/DailyView.vue",
  );
  const originalVue = await fs.readFile(vueFile, "utf8");
  try {
    await fs.writeFile(
      vueFile,
      originalVue.replace(
        "<template>",
        '<template>\n  <span id="launcher-hmr-proof" hidden>hmr-ready</span>',
      ),
    );
    await desktop
      .locator("#launcher-hmr-proof")
      .waitFor({ state: "attached", timeout: 15000 });
    assert.equal(
      await desktop.evaluate(() => window.__echoHmrProof),
      "same-renderer",
    );
    console.log(
      "Vite HMR: changed Vue template without reloading the renderer",
    );
  } finally {
    await fs.writeFile(vueFile, originalVue);
  }

  const beforeReload = (await invoke("snapshot")).logs.at(-1)?.id || 0;
  const pythonFile = path.join(root, "config.py");
  const stat = await fs.stat(pythonFile);
  await new Promise((resolve) => setTimeout(resolve, 1000));
  try {
    await fs.utimes(pythonFile, stat.atime, new Date());
    await waitUntil(async () => {
      const result = await invoke("snapshot");
      return result.logs.some(
        (entry) =>
          entry.id > beforeReload &&
          entry.service === "backend" &&
          entry.text.includes("Reloading"),
      );
    }, 15000);
    await desktop.waitForFunction(
      () => window.echoRuntime.client.socket.readyState === 1,
      null,
      { timeout: 20000 },
    );
    console.log(
      "Python reload: root config.py timestamp change triggered server reload",
    );
  } finally {
    await fs.utimes(pythonFile, stat.atime, stat.mtime);
  }

  const beforeRestart = await snapshot();
  assert.equal((await invoke("restart-backend")).ok, true);
  assert.notEqual(
    (await snapshot()).services.backend.pid,
    beforeRestart.services.backend.pid,
  );
  assert.equal((await invoke("devtools")).ok, true);
  await desktop.waitForFunction(() => true);
  await business.close();
  business = null;
  assert.equal((await invoke("restart-desktop")).ok, true);
  assert.notEqual(
    (await snapshot()).services.desktop.pid,
    beforeRestart.services.desktop.pid,
  );
  assert.equal((await invoke("stop")).ok, true);
  assert.ok(await isPortFree(apiPort));
  assert.ok(await isPortFree(vitePort));

  desktop = await start("local");
  assert.ok(desktop.url().startsWith("file:"));
  assert.equal((await snapshot()).services.vite.status, "stopped");
  await business.close();
  business = null;
  assert.equal((await invoke("stop")).ok, true);

  // Cancellation during local build must not start a backend or desktop later.
  if (process.env.ECHO_LAUNCHER_TEST_SYNC === "1") {
    const lockBefore = await fs.readFile(
      path.join(root, "frontend/package-lock.json"),
      "utf8",
    );
    const sync = await invoke("sync");
    assert.equal(sync.ok, true, sync.error);
    assert.equal(
      await fs.readFile(path.join(root, "frontend/package-lock.json"), "utf8"),
      lockBefore,
    );
    console.log(
      "Dependency synchronization: pip install and npm ci passed with control window running; lockfile unchanged",
    );
  }

  await page.locator("#start").click();
  await waitUntil(async () => (await snapshot()).busy);
  assert.equal((await invoke("stop")).ok, true);
  await waitUntil(async () => !(await snapshot()).busy);
  assert.equal((await snapshot()).services.desktop.owned, false);
  assert.ok(await isPortFree(apiPort));

  // Close the control window with a live development session and verify descendants exit.
  await start("development");
  await business.close();
  business = null;
  assert.deepEqual(errors, []);
  await fs.writeFile(
    path.join(output, "summary.json"),
    JSON.stringify(
      {
        passed: [
          "external-working-directory",
          "environment-check",
          "development-mode",
          "preload",
          "websocket",
          "vite-hmr",
          "python-reload",
          "restart-backend",
          "restart-desktop",
          "devtools",
          "local-mode",
          "startup-cancellation",
          "close-cleanup",
        ],
      },
      null,
      2,
    ),
  );
} finally {
  if (business) await business.close();
  const exited = app.waitForEvent("close", { timeout: 20000 });
  await page.evaluate(() => window.close()).catch(() => {});
  await exited;
}
assert.ok(
  await isPortFree(apiPort),
  "backend port is released after launcher close",
);
assert.ok(
  await isPortFree(vitePort),
  "Vite port is released after launcher close",
);
console.log(
  "Launcher Electron integration checks passed; all owned ports released.",
);
