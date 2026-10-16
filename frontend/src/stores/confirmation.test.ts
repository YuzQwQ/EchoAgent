import { createApp, nextTick } from "vue";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ToolConfirmationDialog from "../components/shared/ToolConfirmationDialog.vue";
import { AgentClient } from "../services/agentClient";
import type { AgentEvent, ToolConfirmationRequest } from "../types/messages";
import { useConfirmationStore } from "./confirmation";

const request: ToolConfirmationRequest = {
  confirmationId: "confirm-1",
  tool: "write_text_file",
  action: "write",
  riskLevel: "medium",
  access: ["write"],
  target: "todo.txt",
  actionPreview: [],
  message: "Echo 请求执行受保护工具 write_text_file",
  expiresAt: "2026-07-17T08:00:00.000Z",
};

describe("tool confirmation frontend", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("store prevents duplicate resolution while a decision is in flight", () => {
    const store = useConfirmationStore();
    store.set(request);

    expect(store.beginResolve()?.confirmationId).toBe("confirm-1");
    expect(store.beginResolve()).toBeNull();
    store.fail("retry");
    expect(store.beginResolve()?.confirmationId).toBe("confirm-1");
    store.clear();
    expect(store.visible).toBe(false);
  });

  it("client parses bounded confirmation metadata and sends a boolean decision", () => {
    const events: AgentEvent[] = [];
    const client = new AgentClient({
      getServerAddress: () => "127.0.0.1:18000",
      getAccessToken: () => "",
      getAdminToken: () => "",
    });
    client.subscribe((event) => events.push(event));
    (client as any).handleMessage(
      JSON.stringify({
        type: "tool_confirmation_required",
        confirmation_id: "confirm-1",
        tool: "write_text_file",
        action: "write",
        risk_level: "medium",
        access: ["write"],
        target: "x".repeat(300),
        proposal_id: "proposal-1",
        action_preview: [
          {
            type: "click",
            x: 0.498,
            y: 0.567,
            button: "left",
            clicks: 1,
            unexpected: "must-not-propagate",
          },
        ],
        expected_change: "A tile opens",
        confidence: 0.85,
        content: "must-not-propagate",
        expires_at: request.expiresAt,
      }),
    );

    expect(events[0].type).toBe("tool_confirmation_required");
    if (events[0].type === "tool_confirmation_required") {
      expect(events[0].request.target).toHaveLength(160);
      expect(events[0].request.proposalId).toBe("proposal-1");
      expect(events[0].request.actionPreview).toEqual([
        {
          type: "click",
          x: 0.498,
          y: 0.567,
          button: "left",
          clicks: 1,
          scrollDelta: undefined,
          key: undefined,
          durationMs: undefined,
          textLength: undefined,
        },
      ]);
      expect(events[0].request.confidence).toBe(0.85);
      expect(events[0].request).not.toHaveProperty("content");
    }

    const send = vi.fn();
    (client as any).socket = { readyState: WebSocket.OPEN, send };
    expect(client.sendToolConfirmation("confirm-1", true)).toBe(true);
    expect(JSON.parse(send.mock.calls[0][0])).toEqual({
      type: "tool_confirmation",
      confirmation_id: "confirm-1",
      approved: true,
    });
  });

  it("dialog exposes explicit controls and Escape emits denial", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useConfirmationStore();
    store.set(request);
    const resolve = vi.fn();
    const root = document.createElement("div");
    document.body.appendChild(root);
    const app = createApp(ToolConfirmationDialog, { onResolve: resolve });
    app.use(pinia);
    app.mount(root);
    await nextTick();

    expect(document.body.textContent).toContain("write_text_file");
    expect(document.body.textContent).toContain("todo.txt");
    expect(document.body.textContent).not.toContain("must-not-propagate");
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(resolve).toHaveBeenCalledWith(false);

    app.unmount();
    root.remove();
  });

  it("dialog renders the frozen visual action preview", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useConfirmationStore();
    store.set({
      ...request,
      tool: "execute_window_action",
      target: "极简扫雷",
      actionPreview: [
        { type: "click", x: 0.498, y: 0.567, button: "left", clicks: 1 },
      ],
      expectedChange: "打开一个格子",
      confidence: 0.85,
    });
    const root = document.createElement("div");
    document.body.appendChild(root);
    const app = createApp(ToolConfirmationDialog);
    app.use(pinia);
    app.mount(root);
    await nextTick();

    expect(document.body.textContent).toContain("execute_window_action");
    expect(document.body.textContent).toContain(
      "click · (0.498, 0.567) · left · x1",
    );
    expect(document.body.textContent).toContain("置信度 85%");
    expect(document.body.textContent).toContain("打开一个格子");

    app.unmount();
    root.remove();
  });
});
