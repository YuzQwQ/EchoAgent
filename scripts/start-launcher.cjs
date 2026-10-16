// Keep the control window's executable outside node_modules so npm ci can update it.
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { spawn } = require("node:child_process");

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

if (require.main === module) {
  const root = path.resolve(__dirname, "..");
  try {
    const executable = prepareRuntime(root);
    const env = {
      ...process.env,
      ECHO_NODE: process.env.ECHO_NODE || process.execPath,
    };
    delete env.ELECTRON_RUN_AS_NODE;
    const args = [path.join(root, "frontend/launcher/main.js")];
    const debugPort = Number(env.ECHO_LAUNCHER_DEBUG_PORT);
    if (Number.isInteger(debugPort) && debugPort > 0 && debugPort < 65536)
      args.unshift(
        `--remote-debugging-port=${debugPort}`,
        "--remote-debugging-address=127.0.0.1",
      );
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
      `Cannot open Echo launcher: ${error.message}\nInstall frontend dependencies before opening the launcher.`,
    );
    process.exitCode = 1;
  }
}

module.exports = { prepareRuntime };
