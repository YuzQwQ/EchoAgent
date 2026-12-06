import { chromium } from "playwright";
import assert from "node:assert/strict";
import { spawn, execFileSync } from "node:child_process";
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
const explorerEnvironment = process.argv.includes("--explorer-env");
if (explorerEnvironment) {
  const originalPath = execFileSync(
    path.join(
      process.env.SystemRoot,
      "System32/WindowsPowerShell/v1.0/powershell.exe",
    ),
    [
      "-NoProfile",
      "-Command",
      "[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')",
    ],
    { encoding: "utf8", windowsHide: true },
  ).trim();
  env.PATH = originalPath;
  delete env.ECHO_NODE;
  delete env.ECHO_PYTHON;
  delete env.ECHO_NPM_CLI;
}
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
// Native GUI descendants can inherit OS pipe handles; process exit is the
// bootstrap lifecycle boundary, not EOF from every inherited stdout handle.
const exited = new Promise((resolve) => child.once("exit", resolve));
let browser;
let page;
try {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (child.exitCode !== null && child.exitCode !== 0)
      throw new Error(`Entry exited: ${output}`);
    if (
      (await request(`http://127.0.0.1:${port}/json/version`))?.status === 200
    )
      break;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
  page = browser.contexts()[0].pages()[0];
  await page.locator("h1").waitFor();
  const snapshot = await page.evaluate(() =>
    window.echoLauncher.invoke("snapshot"),
  );
  assert.equal(snapshot.state.root, root);
  assert.equal(await page.evaluate(() => typeof window.require), "undefined");
  const code = await Promise.race([
    exited,
    new Promise((_, reject) =>
      setTimeout(
        () =>
          reject(
            new Error(
              `Bootstrap did not exit (code=${child.exitCode}): ${output}`,
            ),
          ),
        15000,
      ).unref(),
    ),
  ]);
  assert.equal(code, 0, output);
  child.stdout.destroy();
  child.stderr.destroy();
  assert.match(output, /Checking local runtimes/);
  assert.match(output, /Control window ready/);
  assert.equal(
    page.isClosed(),
    false,
    "control window must survive the CMD/PowerShell/Node bootstrap",
  );
  assert.equal(await page.evaluate(() => document.visibilityState), "visible");

  const second = spawn(
    "cmd.exe",
    ["/d", "/c", path.join(root, "Start-Echo.cmd")],
    {
      cwd: os.tmpdir(),
      env,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  let reusedOutput = "";
  second.stdout.on("data", (chunk) => {
    reusedOutput += chunk;
  });
  second.stderr.on("data", (chunk) => {
    reusedOutput += chunk;
  });
  try {
    const secondCode = await Promise.race([
      new Promise((resolve) => second.once("exit", resolve)),
      new Promise((_, reject) =>
        setTimeout(
          () => reject(new Error("Second launch did not exit")),
          15000,
        ).unref(),
      ),
    ]);
    assert.equal(secondCode, 0, reusedOutput);
    assert.match(reusedOutput, /Existing launcher activated/);
    assert.equal(page.isClosed(), false);
    await page.locator("h1").waitFor();
  } finally {
    if (second.exitCode === null) await killTree(second);
    second.stdout.destroy();
    second.stderr.destroy();
  }
  await page.screenshot({
    path: path.join(root, "output/launcher-smoke/entry.png"),
  });
  await page.evaluate(() => window.close());
  await browser.close();
  browser = null;
  for (let i = 0; i < 50 && !(await isPortFree(port)); i++)
    await new Promise((resolve) => setTimeout(resolve, 100));
  assert.ok(await isPortFree(port));
  console.log(
    `Start-Echo.cmd readiness, console exit, independent window and single-instance reuse passed (${explorerEnvironment ? "Explorer PATH" : "configured PATH"}).`,
  );
} finally {
  if (browser) {
    if (page && !page.isClosed())
      await page.evaluate(() => window.close()).catch(() => {});
    await browser.close();
  }
  if (child.exitCode === null) await killTree(child);
}
