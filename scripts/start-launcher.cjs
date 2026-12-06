// Keep the control window's executable outside node_modules so npm ci can update it.
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { spawn } = require("node:child_process");
const { killTree } = require("../frontend/launcher/controller");

function waitForWindow(child, timeoutMs = 30000) {
  return new Promise((resolve, reject) => {
    const finish = (error, status) => {
      clearTimeout(timer);
      child.off("message", onMessage);
      child.off("error", onError);
      child.off("exit", onExit);
      if (error) reject(error);
      else resolve(status);
    };
    const onMessage = (message) => {
      if (message?.channel !== "echo-launcher-bootstrap") return;
      if (["ready", "already-running"].includes(message.status))
        finish(null, message.status);
      else if (message.status === "error")
        finish(
          new Error(
            "Control window initialization failed. Run npm run dev:launcher for diagnostics.",
          ),
        );
    };
    const onError = (error) => finish(error);
    const onExit = (code) =>
      finish(
        new Error(
          `Control process exited (${code}) before its window was ready.`,
        ),
      );
    const timer = setTimeout(
      () =>
        finish(
          new Error(
            "Control window startup timed out. Run npm run dev:launcher for diagnostics.",
          ),
        ),
      timeoutMs,
    );
    child.on("message", onMessage);
    child.once("error", onError);
    child.once("exit", onExit);
  });
}

async function launchDetached(root, options = {}) {
  const executable = options.executable || prepareRuntime(root);
  const env = {
    ...process.env,
    ECHO_NODE: process.env.ECHO_NODE || process.execPath,
  };
  delete env.ELECTRON_RUN_AS_NODE;
  const child = (options.spawnProcess || spawn)(
    executable,
    launcherArgs(root, env),
    {
      cwd: root,
      env,
      windowsHide: true,
      detached: true,
      stdio: ["ignore", "ignore", "ignore", "ipc"],
    },
  );
  let status;
  try {
    status = await waitForWindow(child, options.timeoutMs);
  } catch (error) {
    try {
      if (options.stopProcess || Number.isInteger(child.pid))
        await (options.stopProcess || killTree)(child);
    } catch (cleanupError) {
      throw new Error(
        `${error.message} Cleanup also failed: ${cleanupError.message}`,
        { cause: error },
      );
    }
    throw error;
  }
  if (child.connected) child.disconnect();
  child.unref();
  return status;
}

function launcherArgs(root, env) {
  const args = [path.join(root, "frontend/launcher/main.js")];
  const debugPort = Number(env.ECHO_LAUNCHER_DEBUG_PORT);
  if (Number.isInteger(debugPort) && debugPort > 0 && debugPort < 65536)
    args.unshift(
      `--remote-debugging-port=${debugPort}`,
      "--remote-debugging-address=127.0.0.1",
    );
  return args;
}

function prepareRuntime(root) {
  const source = path.join(root, "frontend/node_modules/electron/dist");
  const runtimeRoot = path.join(
    process.env.LOCALAPPDATA || path.join(os.homedir(), "AppData/Local"),
    "EchoDevelopmentLauncher/runtime",
  );
  if (!fs.existsSync(path.join(source, "version"))) {
    const cached = fs.existsSync(runtimeRoot)
      ? fs
          .readdirSync(runtimeRoot)
          .filter((name) => /^v?\d+\.\d+\.\d+(?:[-.\w]*)$/.test(name))
          .reverse()
      : [];
    for (const version of cached) {
      const directory = path.join(runtimeRoot, version);
      if (
        fs.existsSync(path.join(directory, ".ready")) &&
        fs.existsSync(path.join(directory, "electron.exe"))
      ) {
        console.log(
          "Using the cached launcher runtime; synchronize frontend dependencies in the control window.",
        );
        return path.join(directory, "electron.exe");
      }
    }
  }
  const version = fs.readFileSync(path.join(source, "version"), "utf8").trim();
  if (!/^v?\d+\.\d+\.\d+(?:[-.\w]*)$/.test(version))
    throw new Error("Invalid installed Electron version.");
  const runtime = path.join(runtimeRoot, version);
  const ready = path.join(runtime, ".ready");
  if (!fs.existsSync(ready)) {
    console.log(
      "Preparing the launcher runtime (first start for this Electron version)...",
    );
    fs.cpSync(source, runtime, { recursive: true });
    fs.writeFileSync(ready, version, "utf8");
  }
  return path.join(runtime, "electron.exe");
}

if (require.main === module)
  (async () => {
    const root = path.resolve(__dirname, "..");
    try {
      console.log("[Echo] Loading the control-window runtime...");
      if (process.argv.includes("--detach")) {
        const status = await launchDetached(root);
        console.log(
          status === "already-running"
            ? "[Echo] Existing launcher activated."
            : "[Echo] Control window ready; closing the bootstrap console.",
        );
        return;
      }
      const executable = prepareRuntime(root);
      const env = {
        ...process.env,
        ECHO_NODE: process.env.ECHO_NODE || process.execPath,
      };
      delete env.ELECTRON_RUN_AS_NODE;
      const args = launcherArgs(root, env);
      const child = spawn(executable, args, {
        cwd: root,
        env,
        windowsHide: true,
        stdio: "inherit",
      });
      child.on("error", (error) => {
        console.error(error.message);
        process.exitCode = 1;
      });
      child.on("exit", (code) => {
        process.exitCode = code ?? 1;
      });
    } catch (error) {
      console.error(
        `Cannot open Echo launcher: ${error.message}\nCheck local runtimes and frontend dependencies; see docs/development-launcher.md.`,
      );
      process.exitCode = 1;
    }
  })();

module.exports = { prepareRuntime, waitForWindow, launchDetached };
