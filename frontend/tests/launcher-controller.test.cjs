const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const {
  LauncherController,
  Redactor,
  isPortFree,
  isEchoBackend,
  request,
} = require("../launcher/controller");
const { developmentOrigin } = require("../dev-renderer");
const { prepareRuntime } = require("../../scripts/start-launcher.cjs");

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

test("bootstrap can recover using its cache after an interrupted dependency installation", (t) => {
  const { root } = fixture(t);
  const original = process.env.LOCALAPPDATA;
  process.env.LOCALAPPDATA = path.join(root, "appdata");
  t.after(() => {
    if (original === undefined) delete process.env.LOCALAPPDATA;
    else process.env.LOCALAPPDATA = original;
  });
  const cached = path.join(
    process.env.LOCALAPPDATA,
    "EchoDevelopmentLauncher/runtime/39.2.7",
  );
  fs.mkdirSync(cached, { recursive: true });
  fs.writeFileSync(path.join(cached, ".ready"), "39.2.7");
  fs.writeFileSync(path.join(cached, "electron.exe"), "test-only");
  assert.equal(prepareRuntime(root), path.join(cached, "electron.exe"));
});

function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "echo-launcher-test-"));
  const manager = new LauncherController({
    root,
    runtime: { python: process.execPath, node: process.execPath },
  });
  t.after(async () => {
    await manager.stopAll();
    fs.rmSync(root, { recursive: true, force: true });
  });
  return { root, manager };
}

async function serve(t, handler) {
  const server = http.createServer(handler);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => new Promise((resolve) => server.close(resolve)));
  return { server, port: server.address().port };
}

test("readiness accepts a Vite client with an inline source map while still bounding large responses", async (t) => {
  const { port } = await serve(t, (req, res) => {
    res.end(
      req.url === "/large"
        ? "x".repeat(2 * 1024 * 1024)
        : "WebSocket" + "x".repeat(180000),
    );
  });
  const result = await request(`http://127.0.0.1:${port}/@vite/client`);
  assert.equal(result.status, 200);
  assert.ok(result.body.includes("WebSocket"));
  assert.equal(await request(`http://127.0.0.1:${port}/large`), null);
});

test("only loopback HTTP development origins are accepted", () => {
  assert.equal(
    developmentOrigin("http://127.0.0.1:5173/index.html"),
    "http://127.0.0.1:5173",
  );
  assert.equal(developmentOrigin(""), null);
  for (const url of [
    "https://example.com",
    "http://example.com",
    "file:///tmp/a",
    "http://user:pass@localhost:5173",
  ]) {
    assert.throws(() => developmentOrigin(url));
  }
});

test("configured values and credential fields are redacted, including across output chunks", async (t) => {
  const { manager, root } = fixture(t);
  fs.writeFileSync(
    path.join(root, ".env"),
    'PRIMARY_MODEL_API_KEY="custom-test-credential-123"\n',
  );
  manager.redactor.refresh();
  const record = manager.startProcess("maintenance", process.execPath, [
    "-e",
    `process.stdout.write('custom-test-'); setTimeout(() => {process.stdout.write('credential-123\\n'); console.log('api_key=other-sensitive-value');}, 30);`,
  ]);
  await record.done;
  const stored = fs.readFileSync(manager.logFile, "utf8");
  assert.ok(!stored.includes("custom-test-credential-123"));
  assert.ok(!stored.includes("other-sensitive-value"));
  assert.ok(manager.logs.some((entry) => entry.text === "[REDACTED]"));
});

test("log memory and lines stay bounded and clear removes persisted history", (t) => {
  const { manager } = fixture(t);
  for (let index = 0; index < 1100; index += 1)
    manager.log("backend", `${index} ` + "x".repeat(4000));
  assert.equal(manager.logs.length, 1000);
  assert.ok(manager.logs.every((entry) => entry.text.length <= 3000));
  assert.ok(fs.existsSync(`${manager.logFile}.previous`));
  assert.ok(fs.statSync(manager.logFile).size <= 1024 * 1024 + 4000);
  manager.clearLogs();
  assert.equal(manager.logs.length, 0);
  assert.equal(fs.readFileSync(manager.logFile, "utf8"), "");
  assert.ok(!fs.existsSync(`${manager.logFile}.previous`));
});

test("duplicate processes are prevented and owned child trees release their port", async (t) => {
  const { manager } = fixture(t);
  const script = `const {spawn}=require('child_process'); const c=spawn(process.execPath,['-e',"require('http').createServer((q,s)=>s.end('ok')).listen(0,'127.0.0.1',function(){console.log('PORT='+this.address().port)})"],{stdio:['ignore','pipe','pipe']}); c.stdout.pipe(process.stdout); setInterval(()=>{},1000);`;
  manager.startProcess("backend", process.execPath, ["-e", script]);
  assert.throws(
    () => manager.startProcess("backend", process.execPath, []),
    /已有运行/,
  );
  let port;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    port = manager.logs
      .find((entry) => /^PORT=\d+$/.test(entry.text))
      ?.text.split("=")[1];
    if (port) break;
    await delay(50);
  }
  assert.ok(port, "grandchild HTTP server became ready");
  assert.equal(await isPortFree(Number(port)), false);
  await manager.stopAll();
  assert.equal(manager.children.size, 0);
  assert.equal(await isPortFree(Number(port)), true);
});

test("external Echo backend remains alive after stop", async (t) => {
  const { port } = await serve(t, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(
      JSON.stringify(
        req.url === "/health"
          ? { status: "ok", model: "fixture" }
          : {
              info: { title: "Echo API Service" },
              paths: { "/runtime-config": {} },
            },
      ),
    );
  });
  const { manager } = fixture(t);
  manager.backendPort = port;
  manager.apiUrl = `http://127.0.0.1:${port}`;
  await manager.startBackend(manager.epoch);
  assert.equal(manager.states.backend.status, "external");
  await assert.rejects(manager.run("restart-backend"), /不由本启动器管理/);
  await manager.stopAll();
  assert.equal(await isEchoBackend(manager.apiUrl), true);
});

test("an unrelated occupied port is rejected without terminating its listener", async (t) => {
  const { port } = await serve(t, (_req, res) => res.end("other application"));
  const { manager } = fixture(t);
  manager.backendPort = port;
  manager.apiUrl = `http://127.0.0.1:${port}`;
  await assert.rejects(manager.startBackend(manager.epoch), /端口.*已被占用/);
  assert.equal(await isPortFree(port), false);
  assert.equal(manager.children.size, 0);
});

test("failed child commands report failure rather than readiness", async (t) => {
  const { manager } = fixture(t);
  await assert.rejects(
    manager.command(
      "build",
      process.execPath,
      ["-e", "process.exit(7)"],
      manager.epoch,
    ),
    /执行失败/,
  );
  assert.equal(manager.states.build.status, "failed");
  assert.equal(manager.children.size, 0);
});

test("stop cancels a pending start and no subsequent desktop is spawned", async (t) => {
  const { manager } = fixture(t);
  let release;
  manager.checkEnvironment = () =>
    new Promise((resolve) => {
      release = resolve;
    });
  manager.startBackend = async (epoch) => manager.assertActive(epoch);
  let desktopStarts = 0;
  manager.startDesktop = async () => {
    desktopStarts += 1;
  };
  const starting = manager.run("start");
  await assert.rejects(manager.run("start"), /正在执行/);
  await manager.stopAll();
  release();
  await assert.rejects(starting, /取消/);
  assert.equal(desktopStarts, 0);
  assert.equal(manager.busy, false);
});

test("stop cancels a long-running startup command", async (t) => {
  const { manager } = fixture(t);
  manager.checkEnvironment = (epoch) =>
    manager.command(
      "maintenance",
      process.execPath,
      ["-e", "setInterval(()=>{},1000)"],
      epoch,
    );
  const starting = manager.run("start");
  const rejected = assert.rejects(starting, /取消/);
  await delay(100);
  await manager.stopAll();
  await rejected;
  assert.equal(manager.children.size, 0);
});

test("environment checks give a readable missing runtime error", async (t) => {
  const { manager, root } = fixture(t);
  manager.runtime.python = path.join(root, "missing-python.exe");
  await assert.rejects(manager.run("check"), /Python 未找到/);
  assert.equal(manager.busy, false);
});

test("dependency sync is prohibited during an active session", async (t) => {
  const { manager } = fixture(t);
  manager.startProcess("backend", process.execPath, [
    "-e",
    "setInterval(()=>{},1000)",
  ]);
  await assert.rejects(manager.run("sync"), /先停止会话/);
  assert.ok(manager.children.has("backend"));
});

test("cancelling dependency sync prevents the next installer from starting", async (t) => {
  const { manager, root } = fixture(t);
  manager.runtime.npm = path.join(root, "npm-cli.js");
  fs.writeFileSync(manager.runtime.npm, "test-only");
  let release;
  let calls = 0;
  manager.command = async (_name, _command, _args, epoch) => {
    calls += 1;
    await new Promise((resolve) => {
      release = resolve;
    });
    manager.assertActive(epoch);
  };
  const syncing = manager.run("sync");
  const rejected = assert.rejects(syncing, /取消/);
  await manager.stopAll();
  release();
  await rejected;
  assert.equal(calls, 1);
});

test("credential refresh also protects rotated and previously configured keys", (t) => {
  const { root } = fixture(t);
  fs.writeFileSync(
    path.join(root, ".env"),
    "PRIMARY_MODEL_API_KEY=first-credential\n",
  );
  const redactor = new Redactor(root);
  fs.writeFileSync(
    path.join(root, ".env"),
    "PRIMARY_MODEL_API_KEY=second-credential\n",
  );
  redactor.refresh();
  assert.equal(
    redactor.clean("first-credential second-credential"),
    "[REDACTED] [REDACTED]",
  );
});
