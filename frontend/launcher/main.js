const { app, BrowserWindow, ipcMain, shell } = require("electron");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { LauncherController } = require("./controller");

app.setName("Echo Development Launcher");
app.setPath(
  "userData",
  process.env.ECHO_LAUNCHER_USER_DATA ||
    path.join(app.getPath("appData"), "EchoDevelopmentLauncher"),
);
let window = null;
let controller = null;
let quitting = false;
const entry = path.join(__dirname, "index.html");
const entryUrl = pathToFileURL(entry).href;
let startupReported = false;
function reportStartup(status, callback) {
  if (!startupReported) {
    startupReported = true;
    if (process.connected && typeof process.send === "function") {
      process.send({ channel: "echo-launcher-bootstrap", status }, () =>
        callback?.(),
      );
      return;
    }
  }
  callback?.();
}

function startupFailed(error) {
  console.error(
    "Launcher initialization failed:",
    controller
      ? controller.redactor.clean(error?.message || "unknown error")
      : "initialization_error",
  );
  reportStartup("error", () => app.exit(1));
}

if (!app.requestSingleInstanceLock()) {
  reportStartup("already-running", () => app.quit());
} else {
  app.on("second-instance", () => {
    if (window) {
      if (window.isMinimized()) window.restore();
      window.show();
      window.focus();
    }
  });

  app
    .whenReady()
    .then(async () => {
      controller = new LauncherController({
        backendPort: Number(process.env.ECHO_LAUNCHER_API_PORT) || 18000,
        vitePort: Number(process.env.ECHO_LAUNCHER_VITE_PORT) || 5173,
      });
      window = new BrowserWindow({
        width: 1160,
        height: 840,
        minWidth: 900,
        minHeight: 660,
        title: "Echo 开发启动器",
        backgroundColor: "#11151d",
        autoHideMenuBar: true,
        show: false,
        webPreferences: {
          preload: path.join(__dirname, "preload.js"),
          contextIsolation: true,
          nodeIntegration: false,
          sandbox: true,
        },
      });
      const send = (channel, payload) => {
        if (window && !window.isDestroyed())
          window.webContents.send(channel, payload);
      };
      controller.on("state", (snapshot) => send("launcher:state", snapshot));
      controller.on("log", (entry) => send("launcher:log", entry));
      controller.on("logs-cleared", () => send("launcher:logs-cleared"));

      ipcMain.handle("launcher:invoke", async (event, action, mode) => {
        if (
          event.sender !== window?.webContents ||
          event.senderFrame?.url !== entryUrl
        )
          return { ok: false, error: "无效的控制窗口。" };
        try {
          if (action === "ready") {
            window.show();
            window.focus();
            reportStartup("ready");
            return { ok: true };
          }
          if (action === "startup-error") {
            startupFailed(
              new Error("Control renderer could not initialize its state."),
            );
            return { ok: false };
          }
          if (action === "snapshot")
            return {
              ok: true,
              state: controller.snapshot(),
              logs: controller.logs,
            };
          if (action === "devtools") controller.openDevTools();
          else if (action === "docs")
            await shell.openExternal(`${controller.apiUrl}/docs`);
          else if (action === "env") {
            const result = await shell.openPath(
              path.join(controller.root, ".env"),
            );
            if (result) throw new Error(result);
          } else if (action === "logs") {
            const result = await shell.openPath(controller.logDir);
            if (result) throw new Error(result);
          } else if (action === "clear") controller.clearLogs();
          else await controller.run(action, mode);
          return { ok: true, state: controller.snapshot() };
        } catch (error) {
          const message = controller.redactor.clean(error.message);
          // User feedback also covers immediate validation errors outside run().
          controller.log("launcher", message, "error");
          return { ok: false, error: message, state: controller.snapshot() };
        }
      });

      window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
      window.webContents.on("will-navigate", (event) => event.preventDefault());
      window.on("close", (event) => {
        if (!quitting) {
          event.preventDefault();
          app.quit();
        }
      });
      window.on("closed", () => {
        window = null;
      });
      await window.loadFile(entry);
    })
    .catch(startupFailed);

  app.on("before-quit", (event) => {
    if (quitting || !controller) return;
    event.preventDefault();
    controller
      .stopAll()
      .then(() => {
        quitting = true;
        app.quit();
      })
      .catch((error) => {
        controller.log("launcher", error.message, "error");
        // Keep the control process alive when a service could not be stopped.
      });
  });
  app.on("window-all-closed", () => app.quit());
}
