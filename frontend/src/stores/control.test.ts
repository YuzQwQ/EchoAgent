import { createApp, nextTick } from "vue";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ControlStatusIndicator from "../components/daily/ControlStatusIndicator.vue";
import ControlLeaseDialog from "../components/shared/ControlLeaseDialog.vue";
import WorkbenchView from "../components/workbench/WorkbenchView.vue";
import { AgentClient } from "../services/agentClient";
import type {
  AgentEvent,
  ControlEvent,
  ControlLeaseRequest,
} from "../types/messages";
import { controlConversationNotice, useControlStore } from "./control";

const leaseRequest: ControlLeaseRequest = {
  confirmationId: "confirmation-1",
  leaseRequestId: "lease-request-1",
  tool: "start_visual_control_session",
  target: "极简扫雷",
  runtimeMode: "chat",
  allowedActions: ["click"],
  allowedKeys: [],
  allowedButtons: ["left"],
  durationSeconds: 30,
  maxActions: 5,
  maxCycles: 5,
  cadenceMs: 800,
  emergencyStop: "停止会先撤销授权并释放输入。",
  message: "Echo 请求连续控制指定窗口。",
  expiresAt: "2026-07-29T12:00:00.000Z",
  visualSkillCount: 0,
  visualSkillIds: [],
  visualLearningEnabled: true,
};

const runningEvent: ControlEvent = {
  type: "control_event",
  event: "control_session_started",
  level: "info",
  timestamp: "2026-07-29T11:59:00.000Z",
  message: "Visual control session started",
  sessionId: "session-1",
  leaseId: "lease-1",
  state: "running",
  target: "极简扫雷",
  objective: "打开一个安全格子",
  cycleCount: 0,
  actionCount: 0,
  remainingActions: 5,
  remainingCycles: 5,
  expiresInSeconds: 30,
  allowedActions: ["click"],
  allowedKeys: [],
  allowedButtons: ["left"],
  history: [],
  visualSkillCount: 0,
  visualSkillIds: [],
  visualLearningEnabled: true,
};

function clientWithEvents(events: AgentEvent[]) {
  const client = new AgentClient({
    getServerAddress: () => "127.0.0.1:18000",
    getAccessToken: () => "",
    getAdminToken: () => "",
  });
  client.subscribe((event) => events.push(event));
  return client;
}

describe("visual control frontend", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    document.body.innerHTML = "";
    vi.restoreAllMocks();
  });

  it("parses bounded lease and control events on the existing client", () => {
    const events: AgentEvent[] = [];
    const client = clientWithEvents(events);
    (client as any).handleMessage(
      JSON.stringify({
        type: "control_lease_confirmation_required",
        confirmation_id: "confirmation-1",
        lease_request_id: "lease-request-1",
        tool: "start_visual_control_session",
        runtime_mode: "chat",
        target: "极简扫雷",
        allowed_actions: ["click"],
        allowed_keys: [],
        allowed_buttons: ["left"],
        duration_seconds: 30,
        max_actions: 5,
        max_cycles: 5,
        cadence_ms: 800,
        emergency_stop: "停止会撤销授权",
        expires_at: leaseRequest.expiresAt,
      }),
    );
    (client as any).handleMessage(
      JSON.stringify({
        type: "control_event",
        event: "control_action_proposed",
        level: "info",
        message: "Vision produced a bounded session decision",
        session_id: "session-1",
        lease_id: "lease-1",
        state: "running",
        target: "极简扫雷",
        objective: "打开一个格子",
        history: [
          {
            cycle: 1,
            scene_summary: "棋盘中央已翻开",
            action: [
              { type: "click", x: 0.5, y: 0.6, button: "left", clicks: 1 },
            ],
            expected_change: "一个未翻开的格子打开",
            outcome: "格子已打开",
            success: true,
            error_type: null,
          },
        ],
        visual_skill_count: 1,
        visual_skill_ids: ["lc_visual"],
        visual_learning_enabled: true,
        actions: [{ type: "click", x: 0.5, y: 0.6, button: "left", clicks: 1 }],
        content: "must-not-propagate",
        frame: "data:image/png;base64,secret",
      }),
    );

    expect(events[0].type).toBe("control_lease_confirmation_required");
    expect(events[1].type).toBe("control_event");
    if (events[1].type === "control_event") {
      expect(events[1].event.actions).toEqual([
        {
          type: "click",
          x: 0.5,
          y: 0.6,
          button: "left",
          clicks: 1,
          scrollDelta: undefined,
          durationMs: undefined,
          key: undefined,
        },
      ]);
      expect(events[1].event).not.toHaveProperty("frame");
      expect(events[1].event).not.toHaveProperty("content");
      expect(events[1].event.history?.[0].cycle).toBe(1);
      expect(events[1].event.visualSkillIds).toEqual(["lc_visual"]);
    }
  });

  it("rejects malformed or unknown control metadata without emitting authorization state", () => {
    const events: AgentEvent[] = [];
    const client = clientWithEvents(events);
    (client as any).handleMessage(
      JSON.stringify({
        type: "control_lease_confirmation_required",
        confirmation_id: "confirmation-1",
        tool: "start_visual_control_session",
        runtime_mode: "chat",
        target: "极简扫雷",
      }),
    );
    (client as any).handleMessage(
      JSON.stringify({
        type: "control_event",
        event: "control_do_anything",
        message: "unsafe",
        session_id: "session-1",
        state: "running",
      }),
    );
    (client as any).handleMessage(
      JSON.stringify({
        type: "control_event",
        event: "control_action_proposed",
        message: "invalid coordinate",
        session_id: "session-1",
        state: "running",
        actions: [{ type: "click", x: 2, y: 0.5 }],
      }),
    );
    expect(events.map((event) => event.type)).toEqual([
      "diagnostic",
      "diagnostic",
      "diagnostic",
    ]);
  });

  it("owns lease decisions, valid commands, and disconnect invalidation", () => {
    const events: AgentEvent[] = [];
    const client = clientWithEvents(events);
    const send = vi.fn();
    (client as any).socket = { readyState: WebSocket.OPEN, send };
    const store = useControlStore();
    store.bindClient(client);
    store.setConnected(true);
    expect(
      store.requestStart({
        windowTitle: "极简扫雷",
        objective: "移动一步",
        allowedActions: ["key_press"],
        allowedKeys: [],
        allowedButtons: [],
        durationSeconds: 30,
        maxActions: 5,
        maxCycles: 5,
        cadenceMs: 800,
      }),
    ).toBe(false);
    expect(store.error).toContain("允许按键");
    store.setPendingLease(leaseRequest);

    expect(store.resolveLease(true)).toBe(true);
    expect(JSON.parse(send.mock.calls[0][0])).toEqual({
      type: "control_lease_confirmation",
      confirmation_id: "confirmation-1",
      approved: true,
    });
    store.applyEvent(runningEvent);
    expect(store.canPause).toBe(true);
    expect(store.pause()).toBe(true);
    expect(JSON.parse(send.mock.calls[1][0])).toEqual({
      type: "visual_control_pause",
    });

    store.setConnected(false);
    expect(store.session?.controllable).toBe(false);
    expect(store.active).toBe(false);
    expect(store.canStop).toBe(false);
    expect(store.pendingLease).toBeNull();
  });

  it("turns pause and terminal events into concise conversation notices", () => {
    expect(
      controlConversationNotice({
        ...runningEvent,
        event: "control_session_paused",
        state: "paused",
        pauseReason: "无法可靠选择下一步",
      }),
    ).toBe("窗口控制已暂停：无法可靠选择下一步");

    expect(
      controlConversationNotice({
        ...runningEvent,
        event: "control_session_terminal",
        state: "completed",
        actionCount: 3,
        cycleCount: 3,
        lastOutcome: "已达到本轮限制",
      }),
    ).toBe("窗口控制已完成，共执行 3 个动作 / 3 轮：已达到本轮限制");

    expect(
      controlConversationNotice({
        ...runningEvent,
        event: "control_frame_observed",
      }),
    ).toBeNull();
  });

  it("submits exact retained-cycle feedback and waits for backend trace success", () => {
    const client = clientWithEvents([]);
    const send = vi.fn();
    (client as any).socket = { readyState: WebSocket.OPEN, send };
    const store = useControlStore();
    store.bindClient(client);
    store.setConnected(true);
    store.applyEvent({
      ...runningEvent,
      history: [
        {
          cycle: 3,
          sceneSummary: "一个深色格子仍未翻开",
          actions: [
            { type: "click", x: 0.42, y: 0.51, button: "left", clicks: 1 },
          ],
          expectedChange: "该格子打开",
          outcome: "没有观察到变化",
          success: false,
          errorType: "effect_not_observed",
        },
      ],
    });

    expect(
      store.requestVisualFeedback({
        cycle: 3,
        verdict: "incorrect",
        label: "重复点击了已打开格",
        correction: "选择颜色更深并带凸起边框的格子。",
      }),
    ).toBe(true);
    const payload = JSON.parse(send.mock.calls[0][0]);
    expect(payload.type).toBe("text");
    const encoded = payload.content
      .split("参数 JSON：", 2)[1]
      .split("\n", 1)[0];
    expect(JSON.parse(encoded)).toEqual({
      session_id: "session-1",
      cycle: 3,
      verdict: "incorrect",
      label: "重复点击了已打开格",
      correction: "选择颜色更深并带凸起边框的格子。",
    });
    expect(store.feedbackState).toBe("submitting");

    store.applyTrace({
      type: "trace_event",
      event: "visual_feedback_recorded",
      session_id: "session-1",
      cycle: 3,
      feedback_id: "vf_test",
    });
    expect(store.feedbackState).toBe("success");
    expect(store.feedbackMessage).toContain("未激活证据");
  });

  it("rejects feedback for a stale cycle without sending it", () => {
    const client = clientWithEvents([]);
    const send = vi.fn();
    (client as any).socket = { readyState: WebSocket.OPEN, send };
    const store = useControlStore();
    store.bindClient(client);
    store.setConnected(true);
    store.applyEvent(runningEvent);

    expect(
      store.requestVisualFeedback({
        cycle: 99,
        verdict: "uncertain",
        label: "无法确认",
        correction: "需要更多可见证据。",
      }),
    ).toBe(false);
    expect(store.feedbackErrorType).toBe("cycle_not_found");
    expect(send).not.toHaveBeenCalled();
  });

  it("keeps one store across lease review, daily mode, and workbench mode", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useControlStore();
    const client = clientWithEvents([]);
    (client as any).socket = { readyState: WebSocket.OPEN, send: vi.fn() };
    store.bindClient(client);
    store.setConnected(true);
    store.setPendingLease(leaseRequest);

    const leaseRoot = document.createElement("div");
    document.body.appendChild(leaseRoot);
    const leaseApp = createApp(ControlLeaseDialog);
    leaseApp.use(pinia);
    leaseApp.mount(leaseRoot);
    await nextTick();
    expect(document.body.textContent).toContain("极简扫雷");
    expect(document.body.textContent).toContain("30 秒");
    expect(document.body.textContent).toContain("left");
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(store.pendingLease).toBeNull();
    leaseApp.unmount();
    leaseRoot.remove();

    store.applyEvent(runningEvent);
    const dailyRoot = document.createElement("div");
    document.body.appendChild(dailyRoot);
    const dailyApp = createApp(ControlStatusIndicator);
    dailyApp.use(pinia);
    dailyApp.mount(dailyRoot);
    await nextTick();
    expect(dailyRoot.textContent).toContain("极简扫雷");
    expect(
      dailyRoot.querySelector('[title="紧急停止连续控制"]'),
    ).not.toBeNull();
    dailyApp.unmount();
    dailyRoot.remove();

    const workbenchRoot = document.createElement("div");
    document.body.appendChild(workbenchRoot);
    const workbenchApp = createApp(WorkbenchView);
    workbenchApp.use(pinia);
    workbenchApp.mount(workbenchRoot);
    await nextTick();
    const controlButton = [...workbenchRoot.querySelectorAll("button")].find(
      (button) => button.textContent?.includes("窗口控制"),
    ) as HTMLButtonElement;
    controlButton.click();
    await nextTick();
    expect(workbenchRoot.textContent).toContain("打开一个安全格子");
    expect(workbenchRoot.textContent).toContain("立即撤销授权并停止输入");
    workbenchApp.unmount();
    workbenchRoot.remove();
  });
});
