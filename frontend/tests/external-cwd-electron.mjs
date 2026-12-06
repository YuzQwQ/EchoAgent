import { _electron as electron } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const output = path.join(root, "output/remediation-phase6");
await fs.mkdir(output, { recursive: true });
const outside = await fs.mkdtemp(path.join(output, "external-cwd-"));
const env = { ...process.env, ECHO_SERVER_ADDRESS: "127.0.0.1:9", ECHO_FORCE_SERVER: "1",
  ECHO_DESKTOP_USER_DATA: path.join(outside, "profile") };
delete env.ELECTRON_RUN_AS_NODE;
delete env.ECHO_DEV_RENDERER_URL;
const app = await electron.launch({
  executablePath: path.join(root, "frontend/node_modules/electron/dist/electron.exe"),
  args: [path.join(root, "frontend/main.js")], cwd: outside, env,
});
try {
  assert.equal(await app.evaluate(() => process.cwd()), outside);
  const main = await app.firstWindow();
  await main.locator(".daily-view").waitFor();
  await main.evaluate(() => window.echoRuntime.client.disconnect());
  const opened = app.waitForEvent("window");
  await main.evaluate(() => {
    window.__selectedMotions = [];
    window.echoDesktop.onPlayMotion((motion) => window.__selectedMotions.push(motion));
    window.echoDesktop.openMotionWindow({ Idle: [{ File: "fixture.motion3.json" }] });
  });
  const motion = await opened;
  await motion.locator(".motion-item").waitFor();
  const expected = fileURLToPath(new URL(motion.url()));
  assert.equal(path.normalize(expected), path.join(root, "frontend/motion.html"));
  assert.equal(await motion.evaluate(() => typeof window.echoDesktop), "undefined");
  await motion.locator(".motion-item").click();
  await main.waitForFunction(() => window.__selectedMotions.length === 1);
  const selected = await main.evaluate(() => window.__selectedMotions[0]);
  assert.equal(selected.group, "Idle");
  assert.equal(selected.index, 0);
  await motion.screenshot({ path: path.join(output, "external-cwd-motion.png") });
  console.log("External-cwd Electron main/motion entry, isolated bridge and action roundtrip passed.");
} finally {
  await app.close();
}
