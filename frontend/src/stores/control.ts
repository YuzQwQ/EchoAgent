import { computed, ref } from "vue";
import { defineStore } from "pinia";
import type { AgentClient } from "../services/agentClient";
import type {
  ControlEvent,
  ControlHistoryEntry,
  ControlLeaseRequest,
  ControlMutation,
  ControlSessionSnapshot,
  TraceEvent,
} from "../types/messages";
import { useSessionStore } from "./session";

const MAX_ACTIVITY = 40;
const ACTIVE_STATES = new Set(["running", "paused", "stopping"]);

export interface ControlStartRequest {
  windowTitle: string;
  objective: string;
  allowedActions: string[];
  allowedKeys: string[];
  allowedButtons: string[];
  durationSeconds: number;
  maxActions: number;
  maxCycles: number;
  cadenceMs: number;
}

export type VisualFeedbackVerdict = "correct" | "incorrect" | "uncertain";

export interface VisualFeedbackRequest {
  cycle: number;
  verdict: VisualFeedbackVerdict;
  label: string;
  correction: string;
}

function bounded(value: string | undefined, limit: number): string | undefined {
  return value?.trim() ? value.trim().slice(0, limit) : undefined;
}

function actionText(event: ControlEvent): string {
  return (event.actions || [])
    .map((action) => {
      const detail = [
        action.button,
        action.key,
        typeof action.x === "number" && typeof action.y === "number"
          ? `${action.x.toFixed(3)},${action.y.toFixed(3)}`
          : "",
      ]
        .filter(Boolean)
        .join(" ");
      return `${action.type}${detail ? ` (${detail})` : ""}`;
    })
    .join(", ");
}

export function controlConversationNotice(event: ControlEvent): string | null {
  if (event.event === "control_session_paused") {
    const reason = bounded(event.pauseReason || event.message, 300);
    return `窗口控制已暂停${reason ? `：${reason}` : "。"}`;
  }
  if (event.event !== "control_session_terminal") return null;

  const state = event.state || "stopped";
  const labels: Partial<Record<ControlEvent["state"] & string, string>> = {
    completed: "已完成",
    stopped: "已停止",
    failed: "失败并结束",
  };
  const label = labels[state];
  const detail = bounded(
    event.lastOutcome || event.pauseReason || event.message,
    300,
  );
  const counts =
    typeof event.actionCount === "number" &&
    typeof event.cycleCount === "number"
      ? `，共执行 ${event.actionCount} 个动作 / ${event.cycleCount} 轮`
      : "";
  return `窗口控制${label || "已结束"}${counts}${detail ? `：${detail}` : "。"}`;
}

export const useControlStore = defineStore("control", () => {
  const pendingLease = ref<ControlLeaseRequest | null>(null);
  const session = ref<ControlSessionSnapshot | null>(null);
  const activity = ref<ControlEvent[]>([]);
  const mutation = ref<ControlMutation>("idle");
  const connected = ref(false);
  const error = ref("");
  const diagnostic = ref("");
  const feedbackState = ref<"idle" | "submitting" | "success" | "error">(
    "idle",
  );
  const feedbackMessage = ref("");
  const feedbackErrorType = ref("");
  const pendingFeedback = ref<{ sessionId: string; cycle: number } | null>(
    null,
  );
  let client: AgentClient | null = null;

  const active = computed(
    () =>
      session.value !== null &&
      session.value.controllable &&
      ACTIVE_STATES.has(session.value.state),
  );
  const canPause = computed(
    () =>
      connected.value &&
      mutation.value === "idle" &&
      session.value?.state === "running" &&
      session.value.controllable,
  );
  const canResume = computed(
    () =>
      connected.value &&
      mutation.value === "idle" &&
      session.value?.state === "paused" &&
      session.value.controllable &&
      session.value.remainingActions > 0 &&
      session.value.remainingCycles > 0 &&
      session.value.expiresInSeconds > 0,
  );
  const canStop = computed(
    () =>
      connected.value &&
      mutation.value === "idle" &&
      active.value &&
      Boolean(session.value?.controllable),
  );

  function bindClient(value: AgentClient): void {
    client = value;
  }

  function setConnected(value: boolean): void {
    connected.value = value;
    mutation.value = "idle";
    if (value) return;
    pendingLease.value = null;
    if (session.value) session.value.controllable = false;
    diagnostic.value = "连接已断开，现有控制授权不可继续使用。";
  }

  function setPendingLease(request: ControlLeaseRequest): void {
    pendingLease.value = request;
    mutation.value = "idle";
    error.value = "";
  }

  function resolveLease(approved: boolean): boolean {
    if (!pendingLease.value || mutation.value !== "idle") return false;
    mutation.value = approved ? "approving" : "denying";
    error.value = "";
    const sent = Boolean(
      client?.sendControlLeaseConfirmation(
        pendingLease.value.confirmationId,
        approved,
      ),
    );
    if (!sent) {
      mutation.value = "idle";
      error.value = "连接不可用，授权决定没有发送。";
      return false;
    }
    pendingLease.value = null;
    return true;
  }

  function fail(message: string): void {
    mutation.value = "idle";
    error.value = bounded(message, 500) || "控制操作失败。";
  }

  function finishAgentTurn(): void {
    if (["requesting", "approving", "denying"].includes(mutation.value)) {
      mutation.value = "idle";
    }
    if (feedbackState.value === "submitting") {
      feedbackState.value = "error";
      feedbackErrorType.value = "tool_call_missing";
      feedbackMessage.value =
        "Echo 没有返回标准视觉反馈工具调用，本次反馈未保存。";
      pendingFeedback.value = null;
    }
  }

  function recordDiagnostic(message: string): void {
    diagnostic.value = bounded(message, 300) || "控制事件格式无效。";
  }

  function requestStart(input: ControlStartRequest): boolean {
    if (!connected.value || mutation.value !== "idle" || active.value)
      return false;
    const title = input.windowTitle.trim().slice(0, 300);
    const objective = input.objective.trim().slice(0, 500);
    if (!title || !objective || !input.allowedActions.length) {
      error.value = "请填写窗口标题、目标并选择至少一种输入动作。";
      return false;
    }
    if (
      input.allowedActions.some((action) =>
        ["key_press", "key_hold"].includes(action),
      ) &&
      !input.allowedKeys.length
    ) {
      error.value = "键盘动作需要明确填写允许按键。";
      return false;
    }
    if (
      input.allowedActions.includes("click") &&
      !input.allowedButtons.length
    ) {
      error.value = "点击动作需要选择至少一个鼠标按钮。";
      return false;
    }
    const prompt = [
      `请使用标准工具 start_visual_control_session 对窗口“${title}”启动有界连续视觉控制。`,
      `目标：${objective}`,
      `允许动作：${input.allowedActions.join(", ")}`,
      `允许按键：${input.allowedKeys.join(", ") || "无"}`,
      `允许鼠标按钮：${input.allowedButtons.join(", ") || "无"}`,
      `时长 ${input.durationSeconds} 秒，最多 ${input.maxActions} 个动作、${input.maxCycles} 个循环，间隔 ${input.cadenceMs} 毫秒。`,
      "必须使用上述精确范围，不要扩大权限。",
    ].join("\n");
    mutation.value = "requesting";
    error.value = "";
    const sent = useSessionStore().sendText(prompt);
    if (!sent) {
      mutation.value = "idle";
      error.value = "连接不可用，控制请求没有发送。";
      return false;
    }
    return true;
  }

  function sendCommand(
    command: "status" | "pause" | "resume" | "stop" | "emergency_stop",
    nextMutation: ControlMutation,
  ): boolean {
    if (!connected.value || !client) return false;
    mutation.value = nextMutation;
    error.value = "";
    if (client.sendControlCommand(command)) return true;
    mutation.value = "idle";
    error.value = "连接不可用，控制命令没有发送。";
    return false;
  }

  const requestStatus = () => sendCommand("status", "idle");
  const pause = () => canPause.value && sendCommand("pause", "pausing");
  const resume = () => canResume.value && sendCommand("resume", "resuming");
  const stop = () => canStop.value && sendCommand("stop", "stopping");
  const emergencyStop = () =>
    connected.value && sendCommand("emergency_stop", "stopping");

  function applyEvent(event: ControlEvent): void {
    activity.value.push(event);
    if (activity.value.length > MAX_ACTIVITY) {
      activity.value.splice(0, activity.value.length - MAX_ACTIVITY);
    }
    mutation.value = "idle";
    if (event.event === "control_command_error") {
      fail(event.message);
      return;
    }
    if (!event.sessionId || !event.state) return;
    const previous =
      session.value?.sessionId === event.sessionId ? session.value : null;
    const pending = pendingLease.value;
    session.value = {
      sessionId: event.sessionId,
      leaseId: event.leaseId || previous?.leaseId || "",
      state: event.state,
      target: event.target || previous?.target || pending?.target || "未知窗口",
      objective: event.objective || previous?.objective || "",
      cycleCount: event.cycleCount ?? previous?.cycleCount ?? 0,
      actionCount: event.actionCount ?? previous?.actionCount ?? 0,
      remainingActions:
        event.remainingActions ??
        previous?.remainingActions ??
        pending?.maxActions ??
        0,
      remainingCycles:
        event.remainingCycles ??
        previous?.remainingCycles ??
        pending?.maxCycles ??
        0,
      expiresInSeconds:
        event.expiresInSeconds ??
        previous?.expiresInSeconds ??
        pending?.durationSeconds ??
        0,
      allowedActions:
        event.allowedActions ||
        previous?.allowedActions ||
        pending?.allowedActions ||
        [],
      allowedKeys:
        event.allowedKeys ||
        previous?.allowedKeys ||
        pending?.allowedKeys ||
        [],
      allowedButtons:
        event.allowedButtons ||
        previous?.allowedButtons ||
        pending?.allowedButtons ||
        [],
      pauseReason: event.pauseReason || previous?.pauseReason,
      lastSceneSummary: event.sceneSummary || previous?.lastSceneSummary,
      lastOutcome: event.lastOutcome || event.message || previous?.lastOutcome,
      history: event.history || previous?.history || [],
      visualSkillCount:
        event.visualSkillCount ??
        previous?.visualSkillCount ??
        pending?.visualSkillCount ??
        0,
      visualSkillIds:
        event.visualSkillIds ||
        previous?.visualSkillIds ||
        pending?.visualSkillIds ||
        [],
      visualLearningEnabled:
        event.visualLearningEnabled ??
        previous?.visualLearningEnabled ??
        pending?.visualLearningEnabled ??
        false,
      controllable: connected.value && ACTIVE_STATES.has(event.state),
    };
    if (event.event === "control_lease_granted") pendingLease.value = null;
  }

  function clearActivity(): void {
    activity.value = [];
  }

  function copyActivityText(): string {
    return activity.value
      .slice(-20)
      .map((event) => {
        const time = event.timestamp
          ? new Date(event.timestamp).toLocaleTimeString("zh-CN", {
              hour12: false,
            })
          : "--:--:--";
        const action = actionText(event);
        return `[${time}] ${event.event}: ${event.message}${action ? ` | ${action}` : ""}`;
      })
      .join("\n");
  }

  function requestVisualFeedback(input: VisualFeedbackRequest): boolean {
    const current = session.value;
    if (!connected.value || !client || !current) {
      feedbackState.value = "error";
      feedbackErrorType.value = "session_unavailable";
      feedbackMessage.value = "当前没有可提交反馈的控制会话。";
      return false;
    }
    if (!current.visualLearningEnabled) {
      feedbackState.value = "error";
      feedbackErrorType.value = "visual_learning_disabled";
      feedbackMessage.value = "视觉技能学习当前未启用。";
      return false;
    }
    const retained: ControlHistoryEntry | undefined = current.history.find(
      (item) => item.cycle === input.cycle,
    );
    const label = input.label.trim().slice(0, 80);
    const correction = input.correction.trim().slice(0, 600);
    if (!retained || !label || !correction) {
      feedbackState.value = "error";
      feedbackErrorType.value = retained
        ? "missing_argument"
        : "cycle_not_found";
      feedbackMessage.value = retained
        ? "请填写标签和纠正说明。"
        : "所选周期已不在当前保留记录中。";
      return false;
    }
    const args = {
      session_id: current.sessionId,
      cycle: retained.cycle,
      verdict: input.verdict,
      label,
      correction,
    };
    const prompt = [
      "请仅使用标准工具 record_visual_feedback 记录我对指定视觉控制周期的明确反馈。",
      `参数 JSON：${JSON.stringify(args)}`,
      "必须原样使用这些 session_id、cycle、verdict、label 和 correction；不要猜测或改写引用。",
      "此操作只记录未激活证据，不要声称已经学会或启用视觉技能。",
    ].join("\n");
    feedbackState.value = "submitting";
    feedbackMessage.value = "正在等待后端保存反馈…";
    feedbackErrorType.value = "";
    pendingFeedback.value = {
      sessionId: current.sessionId,
      cycle: retained.cycle,
    };
    if (client.sendText(prompt)) return true;
    feedbackState.value = "error";
    feedbackErrorType.value = "connection_unavailable";
    feedbackMessage.value = "连接不可用，本次反馈未发送。";
    pendingFeedback.value = null;
    return false;
  }

  function applyTrace(event: TraceEvent): void {
    const pending = pendingFeedback.value;
    if (!pending) return;
    if (event.event === "visual_feedback_recorded") {
      if (
        event.session_id !== pending.sessionId ||
        event.cycle !== pending.cycle
      )
        return;
      feedbackState.value = "success";
      feedbackErrorType.value = "";
      feedbackMessage.value = "这条周期反馈已保存为未激活证据。";
      pendingFeedback.value = null;
      return;
    }
    if (
      event.event === "tool_result" &&
      event.tool === "record_visual_feedback" &&
      event.ok === false
    ) {
      feedbackState.value = "error";
      feedbackErrorType.value = String(
        event.error_type || "visual_feedback_failed",
      );
      feedbackMessage.value = String(event.message || "视觉反馈保存失败。");
      pendingFeedback.value = null;
    }
  }

  return {
    pendingLease,
    session,
    activity,
    mutation,
    connected,
    error,
    diagnostic,
    feedbackState,
    feedbackMessage,
    feedbackErrorType,
    active,
    canPause,
    canResume,
    canStop,
    bindClient,
    setConnected,
    setPendingLease,
    resolveLease,
    fail,
    finishAgentTurn,
    recordDiagnostic,
    requestStart,
    requestStatus,
    pause,
    resume,
    stop,
    emergencyStop,
    applyEvent,
    clearActivity,
    copyActivityText,
    requestVisualFeedback,
    applyTrace,
  };
});
