import { createPinia } from "pinia";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
  type MockInstance,
} from "vitest";
import { createApp, nextTick, type App } from "vue";
import { desktop, type CaptureSource } from "../../services/electronBridge";
import type { ObserverRoute } from "../../services/screenObserver";
import { useRuntimeStore } from "../../stores/runtime";
import { useSettingsStore } from "../../stores/settings";
import CaptureSourceDialog from "./CaptureSourceDialog.vue";

const first: CaptureSource = {
  id: "window:1:0",
  kind: "window",
  name: "Workspace",
  appName: "Editor",
  status: "foreground",
  instanceId: "fixture-first",
  permission: "unapproved",
};
const second: CaptureSource = {
  ...first,
  id: "window:2:0",
  status: "background",
  instanceId: "fixture-second",
};

let app: App;
let list: MockInstance<typeof desktop.listCaptureSources>;
const start =
  vi.fn<(source: CaptureSource, revision: string) => Promise<void>>();
const stop = vi.fn<() => void>();
const getCapabilities = vi.fn<() => Promise<ObserverRoute>>();
const readyCapabilities = {
  available: true,
  destination: "https://vision.example",
  revision: "fixture-revision",
  backendOrigin: "http://127.0.0.1:18000",
} as const satisfies ObserverRoute;

function button(label: string): HTMLButtonElement {
  const match = [...document.querySelectorAll("button")].find(
    (control) => control.textContent?.trim() === label,
  );
  if (!match) throw new Error(`Missing button: ${label}`);
  return match;
}

function sourceSelect(): HTMLSelectElement {
  const match = document.querySelector<HTMLSelectElement>("#capture-source");
  if (!match) throw new Error("Missing source select");
  return match;
}

async function open(): Promise<void> {
  window.dispatchEvent(new Event("echo-select-capture-source"));
  await vi.advanceTimersByTimeAsync(0);
}

async function select(id: string): Promise<void> {
  const control = sourceSelect();
  control.value = id;
  control.dispatchEvent(new Event("change"));
  await nextTick();
}

beforeEach(() => {
  vi.useFakeTimers();
  start.mockReset().mockResolvedValue();
  stop.mockReset();
  getCapabilities.mockReset().mockResolvedValue(readyCapabilities);
  vi.stubGlobal("echoRuntime", { observer: { start, stop, getCapabilities } });
  list = vi
    .spyOn(desktop, "listCaptureSources")
    .mockResolvedValue([first, second]);
  app = createApp(CaptureSourceDialog);
  app.use(createPinia());
  app.mount(document.body.appendChild(document.createElement("div")));
  useRuntimeStore().setConnected(true);
});

afterEach(() => {
  app.unmount();
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("capture source panel", () => {
  it("refreshes or dismisses a candidate without touching active observation", async () => {
    const runtime = useRuntimeStore();
    runtime.observerActive = true;
    runtime.observerSource = "窗口：Active window";

    await open();
    expect(sourceSelect().value).toBe("");
    expect(button("开始观察").disabled).toBe(true);
    expect(document.body.textContent).toContain(
      "当前观察 · 窗口：Active window",
    );
    await select(second.id);
    button("刷新").click();
    await vi.advanceTimersByTimeAsync(0);
    expect(list).toHaveBeenCalledTimes(2);
    expect(sourceSelect().value).toBe(second.id);

    button("取消").click();
    await vi.advanceTimersByTimeAsync(15_000);
    expect(document.querySelector("#capture-source")).toBeNull();
    expect(document.querySelector(".capture-indicator")?.textContent).toContain(
      "Active window",
    );
    expect(list).toHaveBeenCalledTimes(2);
    expect(start).not.toHaveBeenCalled();
    expect(stop).not.toHaveBeenCalled();
  });

  it("renders only windows with their availability and permissions", async () => {
    list.mockResolvedValue([
      first,
      { ...second, permission: "allowed" },
      { id: "window:3:0", kind: "window", name: "Old source" },
      {
        ...first,
        id: "local-window:4",
        instanceId: "fixture-minimized",
        name: "Minimized window",
        permission: "blocked",
        status: "minimized",
      },
      {
        id: "local-window:5",
        kind: "window",
        name: "Unavailable window",
        status: "unavailable",
      },
      { id: "screen:6:0", kind: "screen", name: "Legacy display" },
    ]);

    await open();
    const rows = [...sourceSelect().options].slice(1);
    expect(rows.map((row) => row.textContent?.trim())).toEqual([
      "窗口：Workspace · Editor · #1 · 前台 · 未授权",
      "窗口：Workspace · Editor · #2 · 后台 · 本次允许",
      "窗口：Old source · 状态未知 · 未授权",
      "窗口：Minimized window · 已最小化 · 已禁止",
      "窗口：Unavailable window · 不可观察 · 未授权",
    ]);
    expect(rows.map((row) => row.disabled)).toEqual([
      false,
      false,
      true,
      false,
      true,
    ]);
    expect(document.body.textContent).toContain("观察已停止");
    await select("local-window:4");
    expect(button("开始观察").disabled).toBe(true);
    expect(button("解除禁止").disabled).toBe(false);
  });

  it("shows the selected window, sanitized backend and negotiated destination", async () => {
    useSettingsStore().values.serverAddress =
      "https://username:private-pass@bridge.example:8443/private-path?token=private-token#private-fragment";
    getCapabilities.mockResolvedValueOnce({
      ...readyCapabilities,
      backendOrigin: "https://bridge.example:8443",
    });
    await open();
    await select(first.id);

    const contents = document.querySelector('[role="dialog"]')?.textContent;
    expect(contents).toContain("窗口：Workspace");
    expect(contents).toContain("https://bridge.example:8443");
    expect(contents).toContain("https://vision.example");
    expect(contents).toContain("观察会随该窗口显示的标签页变化");
    expect(contents).not.toMatch(/private-|username/);
  });

  it("requires a compatible capability response before granting observation", async () => {
    getCapabilities.mockResolvedValueOnce({
      available: false,
      destination: null,
      revision: null,
      backendOrigin: readyCapabilities.backendOrigin,
    });
    await open();
    await select(first.id);
    expect(button("开始观察").disabled).toBe(true);
    expect(
      document.querySelector("#capture-capability-status")?.textContent,
    ).toContain("后端未提供可用的视觉服务");
    button("重试连接").click();
    await vi.advanceTimersByTimeAsync(0);
    expect(button("开始观察").disabled).toBe(false);
    expect(start).not.toHaveBeenCalled();
  });

  it("blocks and unblocks exactly the selected instance without starting or stopping", async () => {
    let permission: CaptureSource["permission"] = "unapproved";
    const change = vi
      .spyOn(desktop, "setCaptureSourceBlocked")
      .mockImplementation(async (_id, _instanceId, blocked) => {
        permission = blocked ? "blocked" : "unapproved";
        return true;
      });
    list.mockImplementation(async () => [first, { ...second, permission }]);
    await open();
    await select(second.id);

    button("禁止观察").click();
    await vi.advanceTimersByTimeAsync(0);
    expect(change).toHaveBeenLastCalledWith(second.id, second.instanceId, true);
    expect(button("开始观察").disabled).toBe(true);
    expect(sourceSelect().selectedOptions[0].textContent).toContain("已禁止");

    button("解除禁止").click();
    await vi.advanceTimersByTimeAsync(0);
    expect(change).toHaveBeenLastCalledWith(
      second.id,
      second.instanceId,
      false,
    );
    expect(button("开始观察").disabled).toBe(false);
    expect(sourceSelect().selectedOptions[0].textContent).toContain("未授权");
    expect(start).not.toHaveBeenCalled();
    expect(stop).not.toHaveBeenCalled();
  });

  it("does not let a slow refresh restore permission after a block", async () => {
    let finishOldList!: (result: CaptureSource[]) => void;
    let finishNewList!: (result: CaptureSource[]) => void;
    const oldList = new Promise<CaptureSource[]>((resolve) => {
      finishOldList = resolve;
    });
    const newList = new Promise<CaptureSource[]>((resolve) => {
      finishNewList = resolve;
    });
    vi.spyOn(desktop, "setCaptureSourceBlocked").mockResolvedValue(true);
    list
      .mockResolvedValueOnce([{ ...second }])
      .mockReturnValueOnce(oldList)
      .mockReturnValueOnce(newList);
    await open();
    await select(second.id);
    await vi.advanceTimersByTimeAsync(5_000);
    button("禁止观察").click();
    await vi.advanceTimersByTimeAsync(0);

    finishOldList([{ ...second }]);
    await vi.advanceTimersByTimeAsync(0);
    expect(list).toHaveBeenCalledTimes(3);
    expect(sourceSelect().selectedOptions[0].textContent).toContain("已禁止");
    expect(button("开始观察").disabled).toBe(true);

    finishNewList([{ ...second, permission: "blocked" }]);
    await vi.advanceTimersByTimeAsync(0);
  });

  it("clears a stale selection when its source ID is reused", async () => {
    list
      .mockResolvedValueOnce([first, second])
      .mockResolvedValueOnce([
        { ...first, instanceId: "fixture-replacement" },
        second,
      ]);
    await open();
    await select(first.id);
    button("刷新").click();
    await vi.advanceTimersByTimeAsync(0);

    expect(sourceSelect().value).toBe("");
    expect(button("开始观察").disabled).toBe(true);
    expect(document.querySelector('[role="alert"]')?.textContent).toContain(
      "所选窗口实例已变更",
    );
    expect(document.querySelector("#capture-permission-toggle")).toBeNull();
    expect(start).not.toHaveBeenCalled();
  });

  it("serializes periodic refresh and clears a candidate only when it is gone", async () => {
    let complete!: (result: CaptureSource[]) => void;
    const pending = new Promise<CaptureSource[]>((resolve) => {
      complete = resolve;
    });
    list.mockResolvedValueOnce([first, second]).mockReturnValueOnce(pending);
    await open();
    await select(first.id);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(button("刷新").disabled).toBe(true);
    expect(button("开始观察").disabled).toBe(false);
    await vi.advanceTimersByTimeAsync(15_000);
    expect(list).toHaveBeenCalledTimes(2);

    complete([second]);
    await vi.advanceTimersByTimeAsync(0);
    expect(sourceSelect().value).toBe("");
    expect(document.querySelector('[role="alert"]')?.textContent).toContain(
      "所选来源已不可用",
    );
    expect(button("开始观察").disabled).toBe(true);
    expect(start).not.toHaveBeenCalled();
    expect(stop).not.toHaveBeenCalled();
  });

  it("reports a failed enumeration and recovers into an empty state", async () => {
    list
      .mockRejectedValueOnce(new Error("Unavailable"))
      .mockResolvedValueOnce([]);
    await open();
    expect(document.querySelector('[role="alert"]')?.textContent).toContain(
      "无法读取来源",
    );
    button("刷新").click();
    await vi.advanceTimersByTimeAsync(0);
    expect(document.querySelector('[role="status"]')?.textContent).toContain(
      "没有可用窗口",
    );
    expect(button("开始观察").disabled).toBe(true);
    expect(stop).not.toHaveBeenCalled();
  });

  it("discards the closed panel's enumeration before reopening the list", async () => {
    let complete!: (result: CaptureSource[]) => void;
    const pending = new Promise<CaptureSource[]>((resolve) => {
      complete = resolve;
    });
    list.mockReturnValueOnce(pending).mockResolvedValueOnce([second]);

    await open();
    button("取消").click();
    await open();
    expect(list).toHaveBeenCalledTimes(1);
    expect([...sourceSelect().options].map((item) => item.value)).toEqual([""]);

    complete([first]);
    await vi.advanceTimersByTimeAsync(0);
    expect(list).toHaveBeenCalledTimes(2);
    expect([...sourceSelect().options].map((item) => item.value)).toEqual([
      "",
      second.id,
    ]);
    expect(stop).not.toHaveBeenCalled();
  });

  it("cancels a start already in progress", async () => {
    let complete!: () => void;
    start.mockReturnValueOnce(
      new Promise<void>((resolve) => {
        complete = resolve;
      }),
    );
    await open();
    await select(second.id);
    button("开始观察").click();
    expect(start).toHaveBeenCalledWith(second, readyCapabilities.revision);
    await nextTick();
    expect(document.body.textContent).toContain("正在准备观察");
    button("取消").click();
    expect(stop).toHaveBeenCalledTimes(1);
    complete();
    await vi.advanceTimersByTimeAsync(15_000);
    expect(document.querySelector("#capture-source")).toBeNull();
    expect(list).toHaveBeenCalledTimes(1);
  });
});
