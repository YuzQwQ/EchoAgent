const { test } = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const {
  waitForWindow,
  launchDetached,
} = require("../../scripts/start-launcher.cjs");

function childProcess() {
  const child = new EventEmitter();
  child.connected = true;
  child.exitCode = null;
  child.signalCode = null;
  child.disconnect = () => {
    child.connected = false;
  };
  child.unref = () => {
    child.unreferenced = true;
  };
  return child;
}

test("readiness ignores unrelated messages and accepts only the bootstrap channel", async () => {
  const child = childProcess();
  const ready = waitForWindow(child, 1000);
  child.emit("message", { status: "ready" });
  child.emit("message", {
    channel: "echo-launcher-bootstrap",
    status: "ready",
  });
  assert.equal(await ready, "ready");
  assert.equal(child.listenerCount("message"), 0);
});

test("an early clean exit is still a startup failure", async () => {
  const child = childProcess();
  const ready = waitForWindow(child, 1000);
  child.emit("exit", 0);
  await assert.rejects(ready, /before.*ready/i);
});

test("startup errors and missing readiness do not wait forever", async () => {
  const child = childProcess();
  const ready = waitForWindow(child, 1000);
  child.emit("message", {
    channel: "echo-launcher-bootstrap",
    status: "error",
  });
  await assert.rejects(ready, /initializ/i);
  await assert.rejects(waitForWindow(childProcess(), 15), /timed out/i);
});

test("detach waits for readiness, then disconnects and unreferences the control process", async () => {
  const child = childProcess();
  let options;
  const pending = launchDetached("fixture", {
    executable: "fixture-electron",
    spawnProcess: (_exe, _args, opts) => {
      options = opts;
      return child;
    },
  });
  assert.equal(child.unreferenced, undefined);
  child.emit("message", {
    channel: "echo-launcher-bootstrap",
    status: "ready",
  });
  assert.equal(await pending, "ready");
  assert.equal(child.connected, false);
  assert.equal(child.unreferenced, true);
  assert.equal(options.stdio[3], "ipc");
});

test("a failed start cleans only its new child and preserves the original failure", async () => {
  const child = childProcess();
  let stopped;
  const pending = launchDetached("fixture", {
    executable: "fixture-electron",
    spawnProcess: () => child,
    stopProcess: async (target) => {
      stopped = target;
    },
  });
  child.emit("message", {
    channel: "echo-launcher-bootstrap",
    status: "error",
  });
  await assert.rejects(pending, /initializ/i);
  assert.equal(stopped, child);
});

test("single-instance reuse detaches successfully without stopping a launcher", async () => {
  const child = childProcess();
  let stopped = false;
  const pending = launchDetached("fixture", {
    executable: "fixture-electron",
    spawnProcess: () => child,
    stopProcess: async () => {
      stopped = true;
    },
  });
  child.emit("message", {
    channel: "echo-launcher-bootstrap",
    status: "already-running",
  });
  assert.equal(await pending, "already-running");
  assert.equal(stopped, false);
});

test("a spawn error without a PID keeps the original actionable error", async () => {
  const child = childProcess();
  const pending = launchDetached("fixture", {
    executable: "missing-electron",
    spawnProcess: () => child,
  });
  child.emit("error", new Error("spawn missing-electron ENOENT"));
  await assert.rejects(pending, /ENOENT/);
});

test("cleanup failure does not hide the startup failure", async () => {
  const child = childProcess();
  const pending = launchDetached("fixture", {
    executable: "fixture-electron",
    spawnProcess: () => child,
    stopProcess: async () => {
      throw new Error("cleanup denied");
    },
  });
  child.emit("message", {
    channel: "echo-launcher-bootstrap",
    status: "error",
  });
  await assert.rejects(
    pending,
    (error) =>
      /initialization/.test(error.message) &&
      /cleanup denied/.test(error.message),
  );
});
