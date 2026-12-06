const api = window.echoLauncher;
const labels = {
  backend: "后端",
  vite: "Vite",
  desktop: "桌面端",
  build: "构建",
  maintenance: "环境",
  launcher: "启动器",
};
const statuses = {
  stopped: "未启动",
  starting: "启动中",
  running: "运行中",
  stopping: "停止中",
  external: "外部运行",
  failed: "已失败",
};
let mode = "development";
let logs = [];
let state = null;
const $ = (id) => document.getElementById(id);

function renderState(next) {
  state = next;
  const active = Object.values(next.services).some(
    (service) => service.status !== "stopped" && service.status !== "failed",
  );
  if (active || next.busy) mode = next.mode;
  $("session-state").textContent = next.busy
    ? "正在处理…"
    : active
      ? "会话运行中"
      : "就绪";
  document.querySelectorAll("[data-mode]").forEach((button) => {
    button.disabled = active || next.busy;
    button.classList.toggle("selected", button.dataset.mode === mode);
    button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
  });
  $("start").disabled = next.busy || active;
  $("stop").disabled = !active && !next.busy;
  $("check").disabled = next.busy;
  $("sync").disabled = next.busy || active;
  $("restart-backend").disabled = next.busy || !next.services.backend.owned;
  $("restart-desktop").disabled =
    next.busy ||
    !["running", "external"].includes(next.services.backend.status);
  $("devtools").disabled = next.services.desktop.status !== "running";
  for (const service of ["backend", "vite", "desktop"]) {
    const item = next.services[service];
    $(`${service}-status`).textContent = statuses[item.status] || item.status;
    $(`${service}-dot`).className = `dot ${item.status}`;
    const address =
      service === "backend"
        ? next.apiUrl
        : service === "vite"
          ? next.viteUrl
          : "独立桌面进程";
    $(`${service}-detail`).textContent =
      item.status === "external"
        ? `${address} · 由外部管理`
        : `${address}${item.pid ? ` · PID ${item.pid}` : ""}`;
  }
  $("environment").textContent =
    `.env ${next.environment.envFile ? "已找到" : "未创建"} · 前端依赖${next.environment.dependencies ? "已安装" : "待安装"}`;
  $("project-root").textContent = next.root;
  $("project-root").title =
    `Python: ${next.environment.python}\nNode: ${next.environment.node}`;
  if (next.error) showError(next.error);
}

function showError(error) {
  $("error").textContent = error || "";
  $("error").hidden = !error;
}

function renderLogs() {
  const filter = $("filter").value;
  const visible = logs.filter(
    (entry) => filter === "all" || entry.service === filter,
  );
  const container = $("log-output");
  const fragment = document.createDocumentFragment();
  for (const entry of visible) {
    const line = document.createElement("div");
    line.className = `log-line ${entry.level}`;
    for (const [className, value] of [
      [
        "log-time",
        new Date(entry.time).toLocaleTimeString("zh-CN", { hour12: false }),
      ],
      ["log-source", labels[entry.service] || entry.service],
      ["log-text", entry.text],
    ]) {
      const span = document.createElement("span");
      span.className = className;
      span.textContent = value;
      line.append(span);
    }
    fragment.append(line);
  }
  if (!visible.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "暂无日志。启动会话后将在此显示。";
    fragment.append(empty);
  }
  const scrollTop = container.scrollTop;
  container.replaceChildren(fragment);
  $("log-count").textContent = `${logs.length} 条`;
  container.scrollTop = $("follow").checked
    ? container.scrollHeight
    : scrollTop;
}

let scheduled = false;
function scheduleLogs() {
  if (scheduled) return;
  scheduled = true;
  requestAnimationFrame(() => {
    scheduled = false;
    renderLogs();
  });
}

document.querySelectorAll("[data-mode]").forEach((button) =>
  button.addEventListener("click", () => {
    mode = button.dataset.mode;
    if (state) renderState(state);
    $("mode-note").textContent =
      mode === "development"
        ? "前端修改自动更新；Python 修改自动重载。配置或桌面主进程修改后，使用下方重启按钮。"
        : "启动前检查并构建前端，使用本地文件运行。修改代码后重新启动即可，无需打包。";
  }),
);

document.querySelectorAll("[data-action]").forEach((button) =>
  button.addEventListener("click", async () => {
    showError("");
    if (
      ["start", "check", "sync", "restart-backend", "restart-desktop"].includes(
        button.dataset.action,
      )
    )
      button.disabled = true;
    try {
      const result = await api.invoke(button.dataset.action, mode);
      if (result.state) renderState(result.state);
      if (!result.ok) showError(result.error);
    } catch (error) {
      showError(error.message);
      if (state) renderState(state);
    }
  }),
);
$("filter").addEventListener("change", renderLogs);
api.onState(renderState);
api.onLog((entry) => {
  logs.push(entry);
  if (logs.length > 1000) logs.shift();
  scheduleLogs();
});
api.onClear(() => {
  logs = [];
  renderLogs();
});
api
  .invoke("snapshot")
  .then((result) => {
    if (!result.ok) throw new Error(result.error);
    logs = result.logs;
    renderState(result.state);
    renderLogs();
    return api.invoke("ready");
  })
  .catch((error) => {
    showError(error.message);
    api.invoke("startup-error").catch(() => {});
  });
