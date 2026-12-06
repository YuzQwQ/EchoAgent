const { contextBridge, ipcRenderer } = require("electron");

const allowed = new Set([
  "snapshot",
  "ready",
  "startup-error",
  "start",
  "stop",
  "restart-backend",
  "restart-desktop",
  "check",
  "sync",
  "devtools",
  "docs",
  "env",
  "logs",
  "clear",
]);
const subscribe = (channel, listener) => {
  const wrapped = (_event, value) => listener(value);
  ipcRenderer.on(channel, wrapped);
  return () => ipcRenderer.removeListener(channel, wrapped);
};
contextBridge.exposeInMainWorld("echoLauncher", {
  invoke: (action, mode) => {
    if (!allowed.has(action)) return Promise.reject(new Error("未知操作。"));
    return ipcRenderer.invoke("launcher:invoke", action, mode);
  },
  onState: (listener) => subscribe("launcher:state", listener),
  onLog: (listener) => subscribe("launcher:log", listener),
  onClear: (listener) => subscribe("launcher:logs-cleared", listener),
});
