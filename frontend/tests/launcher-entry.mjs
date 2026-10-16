import { chromium } from "playwright";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { request, isPortFree, killTree } = require("../launcher/controller");
const root = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../..",
);
const port = 19333;
assert.ok(await isPortFree(port));
const env = {
  ...process.env,
  ECHO_NODE: process.execPath,
  ECHO_PYTHON: path.join(root, ".venv/Scripts/python.exe"),
  ECHO_LAUNCHER_DEBUG_PORT: String(port),
  ECHO_LAUNCHER_USER_DATA: path.join(
    root,
    "output/launcher-smoke/entry-profile",
  ),
};
delete env.ELECTRON_RUN_AS_NODE;
const child = spawn(
  "cmd.exe",
  ["/d", "/c", path.join(root, "Start-Echo.cmd")],
  {
    cwd: os.tmpdir(),
    env,
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  },
);
let output = "";
child.stdout.on("data", (chunk) => {
  output += chunk;
});
child.stderr.on("data", (chunk) => {
  output += chunk;
});
const exited = new Promise((resolve) => child.once("close", resolve));
let browser;
try {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (child.exitCode !== null) throw new Error(`Entry exited: ${output}`);
    if (
      (await request(`http://127.0.0.1:${port}/json/version`))?.status === 200
    )
      break;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
  const page = browser.contexts()[0].pages()[0];
  await page.locator("h1").waitFor();
  const snapshot = await page.evaluate(() =>
    window.echoLauncher.invoke("snapshot"),
  );
  assert.equal(snapshot.state.root, root);
  assert.equal(await page.evaluate(() => typeof window.require), "undefined");
  await page.screenshot({
    path: path.join(root, "output/launcher-smoke/entry.png"),
  });
  await page.evaluate(() => window.close());
  await browser.close();
  browser = null;
  const code = await Promise.race([
    exited,
    new Promise((_, reject) =>
      setTimeout(() => reject(new Error("Entry did not exit")), 15000).unref(),
    ),
  ]);
  assert.equal(code, 0, output);
  assert.ok(await isPortFree(port));
  console.log(
    "Start-Echo.cmd -> PowerShell -> Node -> control window passed from an external working directory.",
  );
} finally {
  if (browser) await browser.close();
  if (child.exitCode === null) await killTree(child);
}
