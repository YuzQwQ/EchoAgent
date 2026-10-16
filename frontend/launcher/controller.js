const { EventEmitter } = require("node:events");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");
const { StringDecoder } = require("node:string_decoder");

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const SERVICES = ["backend", "vite", "desktop", "build", "maintenance"];

function findOnPath(name) {
  return (process.env.PATH || "")
    .split(path.delimiter)
    .map((directory) => path.join(directory.replace(/^"|"$/g, ""), name))
    .find((candidate) => fs.existsSync(candidate));
}

function resolveRuntime(root) {
  const cached = path.join(
    os.homedir(),
    ".cache/codex-runtimes/codex-primary-runtime/dependencies",
  );
  const node =
    process.env.ECHO_NODE ||
    findOnPath("node.exe") ||
    path.join(cached, "node/bin/node.exe");
  return {
    python:
      process.env.ECHO_PYTHON || path.join(root, ".venv/Scripts/python.exe"),
    node,
    npm:
      process.env.ECHO_NPM_CLI ||
      [
        path.join(root, ".venv/npm/package/bin/npm-cli.js"),
        path.join(path.dirname(node), "node_modules/npm/bin/npm-cli.js"),
      ].find((candidate) => fs.existsSync(candidate)),
    electron: path.join(
      root,
      "frontend/node_modules/electron/dist/electron.exe",
    ),
  };
}

class Redactor {
  constructor(root) {
    this.root = root;
    this.values = new Set();
    this.refresh();
  }

  refresh() {
    const add = (key, value) => {
      if (
        /(key|token|password|secret|authorization)/i.test(key) &&
        typeof value === "string" &&
        value.length >= 4
      ) {
        this.values.add(value);
      }
    };
    Object.entries(process.env).forEach(([key, value]) => add(key, value));
    try {
      const source = fs.readFileSync(path.join(this.root, ".env"), "utf8");
      const pattern =
        /^\s*(?:export\s+)?([\w.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\r\n#]*))/gm;
      for (const match of source.matchAll(pattern))
        add(match[1], (match[2] ?? match[3] ?? match[4]).trim());
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
    }
    const collect = (obj) => {
      if (!obj || typeof obj !== "object") return;
      for (const [key, value] of Object.entries(obj)) {
        add(key, value);
        if (value && typeof value === "object") collect(value);
      }
    };
    try {
      collect(
        JSON.parse(
          fs.readFileSync(
            path.join(this.root, ".echo_runtime_config.json"),
            "utf8",
          ),
        ),
      );
    } catch (error) {
      if (error.code !== "ENOENT" && !(error instanceof SyntaxError))
        throw error;
    }
  }

  clean(value) {
    let text = String(value).replace(/\x1b\[[0-9;]*[A-Za-z]/g, "");
    for (const secret of [...this.values].sort((a, b) => b.length - a.length))
      text = text.split(secret).join("[REDACTED]");
    return text
      .replace(/\bBearer\s+[^\s,;"']+/gi, "Bearer [REDACTED]")
      .replace(
        /((?:[\w-]*(?:api[_-]?key|token|password|secret|authorization))["']?\s*[:=]\s*)[^\r\n,}]+/gi,
        "$1[REDACTED]",
      )
      .replace(/\b(?:sk|fc)-[\w-]{8,}/g, "[REDACTED]")
      .replace(/(https?:\/\/)[^\s/@]+:[^\s/@]+@/g, "$1[REDACTED]@")
      .slice(0, 3000);
  }
}

function request(url) {
  return new Promise((resolve) => {
    let deadline;
    const finish = (result) => {
      clearTimeout(deadline);
      resolve(result);
    };
    const req = http.get(url, { timeout: 900 }, (response) => {
      let body = "";
      response.setEncoding("utf8");
      response.on("data", (chunk) => {
        body += chunk;
        if (body.length > 1024 * 1024) {
          req.destroy();
          finish(null);
        }
      });
      response.on("end", () => finish({ status: response.statusCode, body }));
      response.on("error", () => finish(null));
    });
    req.on("timeout", () => req.destroy());
    req.on("error", () => finish(null));
    deadline = setTimeout(() => {
      req.destroy();
      finish(null);
    }, 1500);
  });
}

function isPortFree(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(false));
    server.listen(port, "127.0.0.1", () => server.close(() => resolve(true)));
  });
}

async function isEchoBackend(base) {
  const health = await request(`${base}/health`);
  try {
    const data = JSON.parse(health?.body || "{}");
    if (
      health?.status !== 200 ||
      data.status !== "ok" ||
      typeof data.model !== "string"
    )
      return false;
    const schema = await request(`${base}/openapi.json`);
    const api = JSON.parse(schema?.body || "{}");
    return (
      api.info?.title === "Echo API Service" &&
      Boolean(api.paths?.["/runtime-config"])
    );
  } catch {
    return false;
  }
}

async function killTree(child) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return;
  if (process.platform === "win32") {
    await new Promise((resolve, reject) => {
      const killer = spawn(
        "taskkill.exe",
        ["/PID", String(child.pid), "/T", "/F"],
        { windowsHide: true, stdio: "ignore" },
      );
      killer.on("error", reject);
      killer.on("exit", (code) => {
        if (code === 0 || child.exitCode !== null || child.signalCode !== null)
          resolve();
        else
          reject(
            new Error(
              `进程树 ${child.pid} 停止失败（${code}），请查看任务管理器。`,
            ),
          );
      });
    });
  } else {
    try {
      process.kill(-child.pid, "SIGTERM");
    } catch (error) {
      if (error.code !== "ESRCH") throw error;
    }
  }
  for (
    let i = 0;
    i < 40 && child.exitCode === null && child.signalCode === null;
    i += 1
  )
    await delay(50);
  if (child.exitCode === null && child.signalCode === null)
    throw new Error(`进程 ${child.pid} 未退出。`);
}

class LauncherController extends EventEmitter {
  constructor(options = {}) {
    super();
    this.root = options.root || path.resolve(__dirname, "../..");
    this.runtime = { ...resolveRuntime(this.root), ...options.runtime };
    this.backendPort = options.backendPort || 18000;
    this.vitePort = options.vitePort || 5173;
    this.apiUrl = `http://127.0.0.1:${this.backendPort}`;
    this.viteUrl = `http://127.0.0.1:${this.vitePort}`;
    this.logDir = options.logDir || path.join(this.root, "output/launcher");
    fs.mkdirSync(this.logDir, { recursive: true });
    this.logFile = path.join(this.logDir, "session.log");
    this.redactor = new Redactor(this.root);
    this.logs = [];
    this.sequence = 0;
    this.children = new Map();
    this.states = Object.fromEntries(
      SERVICES.map((name) => [
        name,
        { status: "stopped", owned: false, pid: null },
      ]),
    );
    this.mode = "development";
    this.busy = false;
    this.stopping = null;
    this.epoch = 0;
    this.error = "";
  }

  snapshot() {
    return {
      root: this.root,
      mode: this.mode,
      busy: this.busy,
      error: this.error,
      apiUrl: this.apiUrl,
      viteUrl: this.viteUrl,
      services: structuredClone(this.states),
      environment: {
        python: this.runtime.python,
        node: this.runtime.node,
        envFile: fs.existsSync(path.join(this.root, ".env")),
        dependencies: fs.existsSync(this.runtime.electron),
      },
    };
  }

  publish() {
    this.emit("state", this.snapshot());
  }
  state(name, patch) {
    Object.assign(this.states[name], patch);
    this.publish();
  }
  assertActive(epoch) {
    if (epoch !== this.epoch) throw new Error("操作已取消。");
  }

  log(service, value, level = "info") {
    const text = this.redactor.clean(value);
    if (!text.trim()) return;
    const entry = {
      id: ++this.sequence,
      time: new Date().toISOString(),
      service,
      level,
      text,
    };
    this.logs.push(entry);
    if (this.logs.length > 1000) this.logs.splice(0, this.logs.length - 1000);
    try {
      if (
        fs.existsSync(this.logFile) &&
        fs.statSync(this.logFile).size > 1024 * 1024
      ) {
        fs.renameSync(this.logFile, `${this.logFile}.previous`);
      }
      fs.appendFileSync(this.logFile, JSON.stringify(entry) + "\n", "utf8");
    } catch {
      /* A diagnostic disk failure must not orphan services. */
    }
    this.emit("log", entry);
  }

  clearLogs() {
    this.logs = [];
    fs.writeFileSync(this.logFile, "", "utf8");
    if (fs.existsSync(`${this.logFile}.previous`))
      fs.unlinkSync(`${this.logFile}.previous`);
    this.emit("logs-cleared");
  }

  childEnv(extra = {}) {
    const env = {
      ...process.env,
      PYTHONUTF8: "1",
      PYTHONIOENCODING: "utf-8",
      PYTHONUNBUFFERED: "1",
      ECHO_PYTHON: this.runtime.python,
      ECHO_NODE: this.runtime.node,
      ECHO_SERVER_ADDRESS: this.apiUrl,
      ECHO_RUNTIME_CONFIG_FILE: path.join(
        this.root,
        ".echo_runtime_config.json",
      ),
      ECHO_FORCE_SERVER: "1",
      ECHO_DEV_RENDERER_URL: this.mode === "development" ? this.viteUrl : "",
      ...extra,
    };
    env.PATH = [
      path.dirname(this.runtime.node),
      path.join(this.root, ".venv/Scripts"),
      env.PATH || "",
    ].join(path.delimiter);
    delete env.ELECTRON_RUN_AS_NODE;
    return env;
  }

  startProcess(name, command, args, options = {}) {
    if (this.children.has(name)) throw new Error(`${name} 已有运行中的进程。`);
    this.log(name, `启动 ${path.basename(command)} ${args.join(" ")}`);
    const child = spawn(command, args, {
      cwd: options.cwd || this.root,
      env: this.childEnv(options.env),
      windowsHide: true,
      stdio:
        name === "desktop"
          ? ["ignore", "pipe", "pipe", "ipc"]
          : ["ignore", "pipe", "pipe"],
      detached: process.platform !== "win32",
    });
    const record = { child, stopping: false, done: null, ready: false };
    if (name === "desktop")
      child.on("message", (message) => {
        if (message?.type === "echo-renderer-ready") record.ready = true;
        if (message?.type === "echo-renderer-error")
          this.log("desktop", message.error || "页面加载失败", "error");
      });
    this.children.set(name, record);
    this.state(name, {
      status: "starting",
      owned: true,
      pid: child.pid || null,
    });
    const buffers = [];
    for (const [stream, level] of [
      [child.stdout, "info"],
      [child.stderr, "stderr"],
    ]) {
      const decoder = new StringDecoder("utf8");
      let buffer = "";
      let dropping = false;
      const consume = (text, flush = false) => {
        buffer += text;
        const lines = buffer.split(/\r?\n|\r/g);
        buffer = lines.pop();
        for (const line of lines) {
          if (!dropping) this.log(name, line, level);
          dropping = false;
        }
        if (buffer.length > 64_000) {
          if (!dropping) this.log(name, "[超长日志行已省略]", level);
          buffer = "";
          dropping = true;
        }
        if (flush && buffer && !dropping) {
          this.log(name, buffer, level);
          buffer = "";
        }
      };
      stream.on("data", (chunk) => consume(decoder.write(chunk)));
      buffers.push(() => consume(decoder.end(), true));
    }
    record.done = new Promise((resolve) => {
      child.once("error", (error) => {
        this.log(name, error.message, "error");
      });
      child.once("close", (code, signal) => {
        buffers.forEach((flush) => flush());
        const failed = !record.stopping && code !== 0;
        if (this.children.get(name) === record) {
          this.children.delete(name);
          this.state(name, {
            status: failed ? "failed" : "stopped",
            owned: false,
            pid: null,
          });
        }
        this.log(
          name,
          `已退出，code=${code} signal=${signal || "-"}${record.stopping ? "（主动停止）" : ""}`,
          failed ? "error" : "info",
        );
        resolve({ code, stopped: record.stopping });
      });
    });
    return record;
  }

  async command(name, command, args, epoch, options = {}) {
    this.assertActive(epoch);
    const record = this.startProcess(name, command, args, options);
    const result = await record.done;
    this.assertActive(epoch);
    if (result.code !== 0)
      throw new Error(`${name} 执行失败，请查看对应日志。`);
  }

  async stopService(name) {
    const record = this.children.get(name);
    if (!record) {
      if (this.states[name].status === "external")
        this.state(name, { status: "stopped", owned: false, pid: null });
      return;
    }
    record.stopping = true;
    this.state(name, { status: "stopping" });
    await killTree(record.child);
    await record.done;
  }

  async stopAll() {
    if (this.stopping) return this.stopping;
    this.epoch += 1;
    this.stopping = (async () => {
      const results = await Promise.allSettled(
        SERVICES.map((name) => this.stopService(name)),
      );
      const failed = results.filter((result) => result.status === "rejected");
      if (failed.length) throw failed[0].reason;
      this.log("launcher", "本次会话已停止；外部后端保持运行。");
    })();
    try {
      await this.stopping;
    } finally {
      this.stopping = null;
      this.publish();
    }
  }

  async waitReady(name, check, epoch, timeout = 40_000) {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
      this.assertActive(epoch);
      if (!this.children.has(name))
        throw new Error(`${name} 在就绪前退出，请查看日志。`);
      if (await check()) {
        this.assertActive(epoch);
        this.state(name, { status: "running" });
        return;
      }
      await delay(200);
    }
    throw new Error(`${name} 启动超时，请查看日志。`);
  }

  async checkEnvironment(epoch) {
    for (const [name, executable] of Object.entries({
      Python: this.runtime.python,
      "Node.js": this.runtime.node,
    })) {
      if (!executable || !fs.existsSync(executable))
        throw new Error(
          `${name} 未找到，请检查安装或配置 ECHO_PYTHON / ECHO_NODE。`,
        );
    }
    await this.command(
      "maintenance",
      this.runtime.python,
      ["--version"],
      epoch,
    );
    await this.command("maintenance", this.runtime.node, ["--version"], epoch);
    await this.command(
      "maintenance",
      this.runtime.python,
      [
        "-c",
        'import fastapi, uvicorn, openai, cv2, speech_recognition, firecrawl; print("Python dependencies OK")',
      ],
      epoch,
    );
    for (const file of [
      "frontend/node_modules/vite/bin/vite.js",
      "frontend/node_modules/vue-tsc/bin/vue-tsc.js",
    ]) {
      if (!fs.existsSync(path.join(this.root, file)))
        throw new Error("前端依赖不完整，请先同步依赖。");
    }
    if (!fs.existsSync(this.runtime.electron))
      throw new Error("Electron 未安装，请先同步依赖。");
    this.log(
      "launcher",
      `环境检查通过；.env ${fs.existsSync(path.join(this.root, ".env")) ? "已找到" : "不存在，可稍后创建"}。`,
    );
  }

  async startBackend(epoch) {
    if (this.children.has("backend")) return;
    if (await isEchoBackend(this.apiUrl)) {
      this.assertActive(epoch);
      this.state("backend", { status: "external", owned: false, pid: null });
      this.log(
        "backend",
        "连接现有 Echo 后端（外部进程）；模式和配置由该进程决定。",
      );
      return;
    }
    if (!(await isPortFree(this.backendPort)))
      throw new Error(
        `端口 ${this.backendPort} 已被占用，且未识别到健康的 Echo 后端。请手动处理后重试。`,
      );
    this.assertActive(epoch);
    const args = [
      path.join(this.root, "scripts/run_backend.py"),
      "--port",
      String(this.backendPort),
    ];
    if (this.mode === "development") args.push("--reload");
    this.startProcess("backend", this.runtime.python, args);
    await this.waitReady("backend", () => isEchoBackend(this.apiUrl), epoch);
  }

  async startVite(epoch) {
    if (this.children.has("vite")) return;
    if (!(await isPortFree(this.vitePort)))
      throw new Error(
        `开发端口 ${this.vitePort} 已被占用，请停止原开发服务后重试。`,
      );
    this.assertActive(epoch);
    this.startProcess(
      "vite",
      this.runtime.node,
      [
        path.join(this.root, "frontend/node_modules/vite/bin/vite.js"),
        "--host",
        "127.0.0.1",
        "--port",
        String(this.vitePort),
        "--strictPort",
      ],
      { cwd: path.join(this.root, "frontend") },
    );
    await this.waitReady(
      "vite",
      async () => {
        const response = await request(`${this.viteUrl}/@vite/client`);
        return response?.status === 200 && response.body.includes("WebSocket");
      },
      epoch,
    );
  }

  async build(epoch) {
    await this.command(
      "build",
      this.runtime.node,
      [
        path.join(this.root, "frontend/node_modules/vue-tsc/bin/vue-tsc.js"),
        "--noEmit",
      ],
      epoch,
      { cwd: path.join(this.root, "frontend") },
    );
    await this.command(
      "build",
      this.runtime.node,
      [path.join(this.root, "frontend/node_modules/vite/bin/vite.js"), "build"],
      epoch,
      { cwd: path.join(this.root, "frontend") },
    );
  }

  async startDesktop(epoch) {
    this.assertActive(epoch);
    if (this.children.has("desktop")) return;
    const args = [path.join(this.root, "frontend/main.js")];
    const debugPort = Number(process.env.ECHO_DESKTOP_DEBUG_PORT);
    if (Number.isInteger(debugPort) && debugPort > 0 && debugPort < 65536)
      args.push(
        `--remote-debugging-port=${debugPort}`,
        "--remote-debugging-address=127.0.0.1",
      );
    this.startProcess("desktop", this.runtime.electron, args, {
      cwd: path.join(this.root, "frontend"),
      env: { ECHO_OPEN_DEVTOOLS: "0" },
    });
    await this.waitReady(
      "desktop",
      async () => this.children.get("desktop")?.ready === true,
      epoch,
    );
  }

  openDevTools() {
    const child = this.children.get("desktop")?.child;
    if (!child?.connected) throw new Error("请先启动桌面端。");
    child.send({ type: "echo-open-devtools" });
  }

  async syncDependencies(epoch) {
    if (this.children.size || this.states.backend.status === "external")
      throw new Error("请先停止会话，再同步依赖。");
    if (!fs.existsSync(this.runtime.python))
      throw new Error("请先创建项目 .venv 虚拟环境。");
    if (!this.runtime.npm || !fs.existsSync(this.runtime.npm))
      throw new Error("未找到 npm CLI，请安装 npm 或设置 ECHO_NPM_CLI。");
    await this.command(
      "maintenance",
      this.runtime.python,
      ["-m", "pip", "install", "-r", "requirements.txt"],
      epoch,
    );
    await this.command(
      "maintenance",
      this.runtime.node,
      [this.runtime.npm, "ci", "--no-audit", "--no-fund"],
      epoch,
      { cwd: path.join(this.root, "frontend") },
    );
    this.log("launcher", "依赖同步完成。");
  }

  async run(action, mode = this.mode) {
    if (action === "stop") return this.stopAll();
    if (this.busy || this.stopping)
      throw new Error("正在执行其他操作，请等待或停止。");
    if (!["development", "local"].includes(mode))
      throw new Error("未知运行模式。");
    if (
      ![
        "start",
        "check",
        "sync",
        "restart-backend",
        "restart-desktop",
      ].includes(action)
    )
      throw new Error("未知操作。");
    if (action === "start" && this.children.size)
      throw new Error("已有运行中的会话，请先停止。");
    if (action === "start") this.mode = mode;
    this.redactor.refresh();
    this.busy = true;
    this.error = "";
    this.publish();
    const epoch = this.epoch;
    try {
      if (action === "check") await this.checkEnvironment(epoch);
      if (action === "sync") await this.syncDependencies(epoch);
      if (action === "start") {
        await this.checkEnvironment(epoch);
        if (this.mode === "local") await this.build(epoch);
        await this.startBackend(epoch);
        if (this.mode === "development") await this.startVite(epoch);
        await this.startDesktop(epoch);
        this.log(
          "launcher",
          "Echo 已就绪。修改 .env 后重启后端；修改 Electron main/preload 后重启桌面。",
        );
      }
      if (action === "restart-backend") {
        if (!this.children.has("backend"))
          throw new Error(
            "后端不由本启动器管理。请停止原后端，再重新启动会话。",
          );
        await this.stopService("backend");
        this.assertActive(epoch);
        await this.startBackend(epoch);
      }
      if (action === "restart-desktop") {
        if (
          !this.children.has("backend") &&
          this.states.backend.status !== "external"
        )
          throw new Error("请先启动会话。");
        await this.stopService("desktop");
        this.assertActive(epoch);
        if (this.mode === "local") await this.build(epoch);
        await this.startDesktop(epoch);
      }
    } catch (error) {
      if (epoch === this.epoch) {
        this.error = this.redactor.clean(error.message);
        this.log("launcher", this.error, "error");
        if (action === "start") await this.stopAll();
      }
      throw error;
    } finally {
      this.busy = false;
      this.publish();
    }
  }
}

module.exports = {
  LauncherController,
  Redactor,
  resolveRuntime,
  request,
  isPortFree,
  isEchoBackend,
  killTree,
};
