import { createApp, nextTick } from "vue";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import TaskPanel from "../components/workbench/TaskPanel.vue";
import { createTask, fetchTasks } from "../services/tasks";
import type { OneShotTask } from "../types/tasks";
import { useTaskStore } from "./tasks";

function task(
  status: OneShotTask["status"] = "completed",
  overrides: Partial<OneShotTask> = {},
): OneShotTask {
  return {
    id: "task_test",
    title: "整理检索结果",
    status,
    created_at: "2026-07-20T08:00:00.000Z",
    updated_at: "2026-07-20T08:01:00.000Z",
    started_at: "2026-07-20T08:00:01.000Z",
    completed_at: status === "completed" ? "2026-07-20T08:01:00.000Z" : null,
    prompt_preview: "搜索 Vault 并整理结果",
    result: status === "completed" ? "整理完成" : "",
    result_truncated: false,
    error: status === "failed" ? "模型请求失败" : "",
    error_type: status === "failed" ? "task_execution_failed" : null,
    activity: status === "completed" ? "任务已完成" : "正在处理",
    confirmation:
      status === "waiting_confirmation"
        ? {
            confirmation_id: "confirm_test",
            tool: "read_clipboard",
            action: "read",
            message: "需要读取剪贴板",
          }
        : null,
    cancel_requested: status === "cancelled",
    ...overrides,
  };
}

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: vi.fn().mockResolvedValue(body),
  } as unknown as Response;
}

function listBody(items: OneShotTask[] = [task()]) {
  return { ok: true, enabled: true, tasks: items };
}

describe("one-shot task frontend", () => {
  beforeEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    localStorage.clear();
    localStorage.setItem("echo_access_token", "read-token");
    localStorage.setItem("echo_admin_token", "admin-token");
    setActivePinia(createPinia());
  });

  it("service uses read credentials for polling and admin credentials for creation", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response(listBody()))
      .mockResolvedValueOnce(response({ ok: true, task: task("queued") }, 201));

    await fetchTasks("127.0.0.1:18000", "read-token", "admin-token");
    await createTask("127.0.0.1:18000", { prompt: "research" }, "admin-token");

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "http://127.0.0.1:18000/tasks",
      expect.objectContaining({
        headers: expect.objectContaining({
          "X-Access-Token": "read-token",
          "X-Admin-Token": "admin-token",
        }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://127.0.0.1:18000/tasks",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({
          "X-Admin-Token": "admin-token",
        }),
      }),
    );
  });

  it("polling is bounded to one timer and stops cleanly", async () => {
    vi.useFakeTimers();
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(response(listBody()));
    const store = useTaskStore();

    store.startPolling();
    store.startPolling();
    await vi.advanceTimersByTimeAsync(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(1500);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    store.stopPolling();
    await vi.advanceTimersByTimeAsync(3000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    vi.useRealTimers();
  });

  it("store applies cancellation and confirmation snapshots", async () => {
    const waiting = task("waiting_confirmation");
    const cancelled = task("cancelled");
    const resumed = task("queued", { confirmation: null });
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response({ ok: true, task: cancelled }))
      .mockResolvedValueOnce(response({ ok: true, task: resumed }));
    const store = useTaskStore();

    store.items = [task("running")];
    expect(await store.cancel("task_test")).toBe(true);
    expect(store.items[0].status).toBe("cancelled");
    expect(store.mutatingIds).not.toContain("task_test");

    store.items = [waiting];
    expect(await store.resolveConfirmation(waiting, true)).toBe(true);
    expect(store.items[0].status).toBe("queued");
    expect(store.mutatingIds).not.toContain("task_test");
  });

  it("component renders terminal and confirmation states", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      response(
        listBody([
          task("completed"),
          task("failed", { id: "task_failed" }),
          task("waiting_confirmation", { id: "task_waiting" }),
        ]),
      ),
    );
    const root = document.createElement("div");
    document.body.appendChild(root);
    const app = createApp(TaskPanel);
    app.use(createPinia());
    app.mount(root);
    await new Promise((resolve) => setTimeout(resolve, 0));
    await nextTick();

    expect(root.textContent).toContain("整理完成");
    expect(root.textContent).toContain("模型请求失败");
    expect(root.textContent).toContain("需要读取剪贴板");
    expect(root.textContent).toContain("允许一次");
    expect(root.textContent).toContain("拒绝");

    app.unmount();
    root.remove();
  });

  it("failed creation preserves the multiline draft", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response(listBody([])))
      .mockResolvedValueOnce(
        response({ detail: { message: "Forbidden" } }, 403),
      );
    const root = document.createElement("div");
    document.body.appendChild(root);
    const app = createApp(TaskPanel);
    app.use(createPinia());
    app.mount(root);
    await new Promise((resolve) => setTimeout(resolve, 0));

    const textarea = root.querySelector("textarea") as HTMLTextAreaElement;
    textarea.value = "第一行\n第二行";
    textarea.dispatchEvent(new Event("input"));
    root
      .querySelector("form")
      ?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await new Promise((resolve) => setTimeout(resolve, 0));
    await nextTick();

    expect(textarea.value).toBe("第一行\n第二行");
    expect(root.textContent).toContain("Forbidden");

    app.unmount();
    root.remove();
  });
});
