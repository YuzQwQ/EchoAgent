import type {
  AgentEvent,
  ControlActionSummary,
  ControlEvent,
  ControlEventName,
  ControlHistoryEntry,
  ControlLeaseRequest,
  ControlSessionState,
  ObserverProtocolEvent,
} from "../types/messages";
import { normalizeServerAddress } from "./runtimeConfig";

export interface AgentClientOptions {
  getServerAddress: () => string;
  getAccessToken: () => string;
  getAdminToken: () => string;
}

class TicketError extends Error {}

const TICKET_TIMEOUT_MS = 10_000;
const RECONNECT_DELAY_MS = 3_000;

type Listener = (event: AgentEvent) => void;
type ObserverListener = (event: ObserverProtocolEvent) => void;
const OBSERVER_VERSION = 1;
const OBSERVER_SESSION_ID =
  /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;

function observerOrigin(value: unknown): string | undefined {
  if (typeof value !== "string" || value.length > 2048) return;
  try {
    const url = new URL(value);
    if (
      (url.protocol === "http:" || url.protocol === "https:") &&
      url.origin === value
    )
      return url.origin;
  } catch {
    return;
  }
}

function parseObserverEvent(
  data: Record<string, unknown>,
): ObserverProtocolEvent | undefined {
  if (data.version !== OBSERVER_VERSION) return;
  if (data.type === "observer_capabilities") {
    if (
      typeof data.request_id !== "string" ||
      !OBSERVER_SESSION_ID.test(data.request_id)
    )
      return;
    if (
      data.available === false &&
      data.destination === null &&
      data.revision === null
    )
      return {
        type: data.type,
        requestId: data.request_id,
        capabilities: { available: false, destination: null, revision: null },
      };
    const destination = observerOrigin(data.destination);
    const revision = data.revision;
    if (
      data.available === true &&
      destination &&
      typeof revision === "string" &&
      revision.length > 0 &&
      revision.length <= 256
    )
      return {
        type: data.type,
        requestId: data.request_id,
        capabilities: { available: true, destination, revision },
      };
    return;
  }
  const sessionId = data.session_id;
  if (typeof sessionId !== "string" || !OBSERVER_SESSION_ID.test(sessionId))
    return;
  switch (data.type) {
    case "observer_started":
    case "observer_stopped":
      return { type: data.type, sessionId };
    case "observer_result": {
      const content = boundedString(data.content, 4000);
      const category = boundedString(data.category, 40);
      if (content && category)
        return { type: data.type, sessionId, content, category };
      return;
    }
    case "observer_error": {
      const errorType = boundedString(data.error_type, 80);
      if (errorType) return { type: data.type, sessionId, errorType };
      return;
    }
  }
}

const CONTROL_STATES = new Set<ControlSessionState>([
  "awaiting_confirmation",
  "running",
  "paused",
  "stopping",
  "stopped",
  "completed",
  "failed",
]);
const CONTROL_EVENTS = new Set<ControlEventName>([
  "control_lease_granted",
  "control_session_started",
  "control_session_paused",
  "control_session_resumed",
  "control_session_stopping",
  "control_session_terminal",
  "control_session_limit",
  "control_session_completed",
  "control_session_failed",
  "control_frame_observed",
  "control_action_proposed",
  "control_action_executed",
  "control_action_verified",
  "control_visual_skills_selected",
  "control_command_result",
  "control_command_error",
  "control_emergency_stop",
]);
const SESSIONLESS_CONTROL_EVENTS = new Set<ControlEventName>([
  "control_command_error",
  "control_emergency_stop",
]);

function boundedString(value: unknown, limit: number): string | undefined {
  return typeof value === "string" && value.trim()
    ? value.trim().slice(0, limit)
    : undefined;
}

function stringList(value: unknown, limit = 20): string[] | null {
  if (!Array.isArray(value)) return null;
  if (value.some((item) => typeof item !== "string")) return null;
  return value.map((item) => item.slice(0, 60)).slice(0, limit);
}

function finiteNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value)
    ? value
    : undefined;
}

function parseLeaseRequest(
  data: Record<string, unknown>,
): ControlLeaseRequest | null {
  const confirmationId = boundedString(data.confirmation_id, 256);
  const leaseRequestId = boundedString(data.lease_request_id, 256);
  const target = boundedString(data.target, 300);
  const expiresAt = boundedString(data.expires_at, 80);
  const allowedActions = stringList(data.allowed_actions);
  const allowedKeys = stringList(data.allowed_keys);
  const allowedButtons = stringList(data.allowed_buttons);
  const durationSeconds = finiteNumber(data.duration_seconds);
  const maxActions = finiteNumber(data.max_actions);
  const maxCycles = finiteNumber(data.max_cycles);
  const cadenceMs = finiteNumber(data.cadence_ms);
  const visualSkillCount = finiteNumber(data.visual_skill_count) ?? 0;
  const visualSkillIds =
    data.visual_skill_ids === undefined
      ? []
      : stringList(data.visual_skill_ids, 8);
  if (
    !confirmationId ||
    !leaseRequestId ||
    data.tool !== "start_visual_control_session" ||
    data.runtime_mode !== "chat" ||
    !target ||
    !expiresAt ||
    !allowedActions ||
    !allowedKeys ||
    !allowedButtons ||
    durationSeconds === undefined ||
    maxActions === undefined ||
    maxCycles === undefined ||
    cadenceMs === undefined ||
    !Number.isInteger(durationSeconds) ||
    !Number.isInteger(maxActions) ||
    !Number.isInteger(maxCycles) ||
    !Number.isInteger(cadenceMs) ||
    durationSeconds <= 0 ||
    maxActions <= 0 ||
    maxCycles <= 0 ||
    cadenceMs <= 0 ||
    !Number.isInteger(visualSkillCount) ||
    visualSkillCount < 0 ||
    visualSkillIds === null
  ) {
    return null;
  }
  return {
    confirmationId,
    leaseRequestId,
    tool: "start_visual_control_session",
    target,
    runtimeMode: "chat",
    allowedActions,
    allowedKeys,
    allowedButtons,
    durationSeconds,
    maxActions,
    maxCycles,
    cadenceMs,
    emergencyStop:
      boundedString(data.emergency_stop, 300) ||
      "紧急停止会立即撤销授权并释放输入。",
    message: boundedString(data.message, 500) || "Echo 请求连续控制指定窗口。",
    expiresAt,
    visualSkillCount,
    visualSkillIds,
    visualLearningEnabled: data.visual_learning_enabled === true,
  };
}

function parseActions(value: unknown): ControlActionSummary[] | null {
  if (!Array.isArray(value)) return null;
  const actions: ControlActionSummary[] = [];
  for (const raw of value.slice(0, 5)) {
    if (!raw || typeof raw !== "object") return null;
    const item = raw as Record<string, unknown>;
    const type = boundedString(item.type, 40);
    if (!type) return null;
    const action: ControlActionSummary = { type };
    for (const key of [
      "x",
      "y",
      "clicks",
      "scroll_delta",
      "duration_ms",
    ] as const) {
      if (item[key] !== undefined && finiteNumber(item[key]) === undefined)
        return null;
    }
    action.x = finiteNumber(item.x);
    action.y = finiteNumber(item.y);
    action.clicks = finiteNumber(item.clicks);
    action.scrollDelta = finiteNumber(item.scroll_delta);
    action.durationMs = finiteNumber(item.duration_ms);
    action.button = boundedString(item.button, 20);
    action.key = boundedString(item.key, 40);
    if (
      (action.x === undefined) !== (action.y === undefined) ||
      (action.x !== undefined &&
        (action.x < 0 || action.x > 1 || action.y! < 0 || action.y! > 1))
    )
      return null;
    actions.push(action);
  }
  return actions;
}

function parseHistory(value: unknown): ControlHistoryEntry[] | null {
  if (!Array.isArray(value)) return null;
  const history: ControlHistoryEntry[] = [];
  for (const raw of value.slice(-20)) {
    if (!raw || typeof raw !== "object") return null;
    const item = raw as Record<string, unknown>;
    const cycle = finiteNumber(item.cycle);
    const actions = parseActions(item.action);
    if (
      cycle === undefined ||
      !Number.isInteger(cycle) ||
      cycle <= 0 ||
      actions === null ||
      typeof item.success !== "boolean"
    )
      return null;
    history.push({
      cycle,
      sceneSummary: boundedString(item.scene_summary, 300) || "",
      actions,
      expectedChange: boundedString(item.expected_change, 400) || "",
      outcome: boundedString(item.outcome, 300) || "",
      success: item.success,
      errorType: boundedString(item.error_type, 120),
    });
  }
  return history;
}

function parseControlEvent(data: Record<string, unknown>): ControlEvent | null {
  if (!CONTROL_EVENTS.has(data.event as ControlEventName)) return null;
  const event = data.event as ControlEventName;
  const state = data.state as ControlSessionState | undefined;
  if (state !== undefined && !CONTROL_STATES.has(state)) return null;
  const sessionId = boundedString(data.session_id, 256);
  if (!SESSIONLESS_CONTROL_EVENTS.has(event) && (!sessionId || !state))
    return null;
  const message = boundedString(data.message, 500);
  if (!message) return null;
  for (const key of [
    "cycle_count",
    "action_count",
    "remaining_actions",
    "remaining_cycles",
    "expires_in_seconds",
    "confidence",
  ] as const) {
    if (data[key] !== undefined && finiteNumber(data[key]) === undefined)
      return null;
  }
  if (data.success !== undefined && typeof data.success !== "boolean")
    return null;
  if (data.stopped !== undefined && typeof data.stopped !== "boolean")
    return null;
  const actions =
    data.actions === undefined ? undefined : parseActions(data.actions);
  if (data.actions !== undefined && actions === null) return null;
  const history =
    data.history === undefined ? undefined : parseHistory(data.history);
  if (data.history !== undefined && history === null) return null;
  const allowedActions =
    data.allowed_actions === undefined
      ? undefined
      : stringList(data.allowed_actions);
  const allowedKeys =
    data.allowed_keys === undefined ? undefined : stringList(data.allowed_keys);
  const allowedButtons =
    data.allowed_buttons === undefined
      ? undefined
      : stringList(data.allowed_buttons);
  const visualSkillIds =
    data.visual_skill_ids === undefined
      ? undefined
      : stringList(data.visual_skill_ids, 8);
  if (
    allowedActions === null ||
    allowedKeys === null ||
    allowedButtons === null ||
    visualSkillIds === null
  )
    return null;
  return {
    type: "control_event",
    event,
    level: ["debug", "info", "warning", "error"].includes(String(data.level))
      ? (data.level as ControlEvent["level"])
      : "info",
    timestamp: boundedString(data.timestamp, 80),
    message,
    sessionId,
    leaseId: boundedString(data.lease_id, 256),
    state,
    target: boundedString(data.target, 300),
    objective: boundedString(data.objective, 500),
    cycleCount: finiteNumber(data.cycle_count),
    actionCount: finiteNumber(data.action_count),
    remainingActions: finiteNumber(data.remaining_actions),
    remainingCycles: finiteNumber(data.remaining_cycles),
    expiresInSeconds: finiteNumber(data.expires_in_seconds),
    allowedActions,
    allowedKeys,
    allowedButtons,
    pauseReason: boundedString(data.pause_reason ?? data.reason, 180),
    sceneSummary: boundedString(
      data.scene_summary ?? data.last_scene_summary,
      500,
    ),
    lastOutcome: boundedString(data.last_outcome, 500),
    confidence: finiteNumber(data.confidence),
    actions: actions || undefined,
    success: typeof data.success === "boolean" ? data.success : undefined,
    errorType: boundedString(data.error_type, 120),
    command: boundedString(data.command, 40),
    stopped: typeof data.stopped === "boolean" ? data.stopped : undefined,
    history: history || undefined,
    visualSkillCount: finiteNumber(data.visual_skill_count),
    visualSkillIds: visualSkillIds || undefined,
    visualLearningEnabled:
      typeof data.visual_learning_enabled === "boolean"
        ? data.visual_learning_enabled
        : undefined,
  };
}

export class AgentClient {
  private socket: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private manuallyClosed = false;
  private listeners = new Set<Listener>();
  private observerListeners = new Set<ObserverListener>();
  private textBuffer = "";
  private chunkActive = false;
  private connectionGeneration = 0;
  private pendingTicket: AbortController | null = null;

  constructor(private readonly options: AgentClientOptions) {}

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  subscribeObserver(listener: ObserverListener): () => void {
    this.observerListeners.add(listener);
    return () => this.observerListeners.delete(listener);
  }

  private emit(event: AgentEvent): void {
    for (const listener of this.listeners) listener(event);
  }

  private async fetchTicket(
    baseUrl: string,
    accessToken: string,
    adminToken: string,
    controller: AbortController,
  ): Promise<string> {
    const headers: Record<string, string> = {};
    if (accessToken) headers["X-Access-Token"] = accessToken;
    if (adminToken) headers["X-Admin-Token"] = adminToken;
    let response: Response;
    try {
      response = await fetch(`${baseUrl}/auth/ws-ticket`, {
        method: "POST",
        headers,
        signal: controller.signal,
      });
    } catch {
      throw new TicketError(
        controller.signal.aborted
          ? "连接工单请求超时，请检查后端服务。"
          : "无法获取连接工单，请检查网络和后端服务。",
      );
    }
    if (!response.ok)
      throw new TicketError(
        `连接工单请求失败（HTTP ${response.status}），请检查凭据和后端工单接口。`,
      );
    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      throw new TicketError("连接工单响应无效，请检查后端服务。");
    }
    const ticket =
      payload && typeof payload === "object" && "ticket" in payload
        ? payload.ticket
        : null;
    if (
      typeof ticket !== "string" ||
      !/^[A-Za-z0-9_-]{1,2048}$/.test(ticket) ||
      ticket === accessToken ||
      ticket === adminToken
    )
      throw new TicketError("连接工单响应无效，请检查后端服务。");
    return ticket;
  }

  private clearReconnect(): void {
    if (this.reconnectTimer !== null) window.clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
  }

  private scheduleReconnect(): void {
    if (this.manuallyClosed || this.reconnectTimer !== null) return;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      void this.connect();
    }, RECONNECT_DELAY_MS);
  }

  async connect(): Promise<void> {
    const generation = ++this.connectionGeneration;
    this.manuallyClosed = false;
    this.clearReconnect();
    this.pendingTicket?.abort();
    this.pendingTicket = null;
    const previousSocket = this.socket;
    this.socket = null;
    previousSocket?.close();
    let timeout: number | undefined;
    let controller: AbortController | null = null;
    try {
      const normalized = normalizeServerAddress(
        this.options.getServerAddress(),
      );
      const url = new URL(`${normalized.wsBaseUrl}/ws/chat`);
      const accessToken = this.options.getAccessToken().trim();
      const adminToken = this.options.getAdminToken().trim();
      if (accessToken || adminToken) {
        controller = new AbortController();
        this.pendingTicket = controller;
        timeout = window.setTimeout(
          () => controller?.abort(),
          TICKET_TIMEOUT_MS,
        );
        const ticket = await this.fetchTicket(
          normalized.baseUrl,
          accessToken,
          adminToken,
          controller,
        );
        url.searchParams.set("ticket", ticket);
      }
      if (generation !== this.connectionGeneration || this.manuallyClosed)
        return;
      const socket = new WebSocket(url.toString());
      this.socket = socket;
      socket.onopen = () => {
        if (this.socket === socket) this.emit({ type: "connected" });
      };
      socket.onmessage = (message) => {
        if (this.socket === socket) this.handleMessage(message.data);
      };
      socket.onerror = () => {
        if (this.socket === socket)
          this.emit({ type: "diagnostic", message: "WebSocket 连接异常" });
      };
      socket.onclose = () => {
        if (this.socket !== socket) return;
        this.socket = null;
        this.emit({ type: "disconnected" });
        this.scheduleReconnect();
      };
    } catch (error) {
      if (generation !== this.connectionGeneration || this.manuallyClosed)
        return;
      this.emit({
        type: "diagnostic",
        message:
          error instanceof TicketError
            ? error.message
            : "连接未建立，请检查服务器地址和网络。",
      });
      this.emit({ type: "disconnected" });
      this.scheduleReconnect();
    } finally {
      if (timeout !== undefined) window.clearTimeout(timeout);
      if (this.pendingTicket === controller) this.pendingTicket = null;
    }
  }

  disconnect(): void {
    this.manuallyClosed = true;
    this.connectionGeneration += 1;
    this.clearReconnect();
    this.pendingTicket?.abort();
    this.pendingTicket = null;
    const socket = this.socket;
    this.socket = null;
    socket?.close();
  }

  isConnected(): boolean {
    return this.socket?.readyState === WebSocket.OPEN;
  }

  connectedServerOrigin(): string | null {
    if (!this.socket || !this.isConnected()) return null;
    const url = new URL(this.socket.url);
    return `${url.protocol === "wss:" ? "https:" : "http:"}//${url.host}`;
  }

  sendText(content: string): boolean {
    return this.send({ type: "text", content, role: "user" });
  }

  sendToolConfirmation(confirmationId: string, approved: boolean): boolean {
    return this.send({
      type: "tool_confirmation",
      confirmation_id: confirmationId,
      approved,
    });
  }

  sendControlLeaseConfirmation(
    confirmationId: string,
    approved: boolean,
  ): boolean {
    return this.send({
      type: "control_lease_confirmation",
      confirmation_id: confirmationId,
      approved,
    });
  }

  sendControlCommand(
    command: "status" | "pause" | "resume" | "stop" | "emergency_stop",
  ): boolean {
    return this.send({ type: `visual_control_${command}` });
  }

  sendImage(content: string, extra: Record<string, unknown> = {}): boolean {
    return this.send({ type: "image", content, ...extra });
  }

  sendAudio(content: string, enableTts: boolean): boolean {
    return this.send({ type: "audio", content, enable_tts: enableTts });
  }

  requestObserverCapabilities(requestId: string): boolean {
    return this.send({
      type: "observer_capabilities",
      version: OBSERVER_VERSION,
      request_id: requestId,
    });
  }

  startObserver(sessionId: string, revision: string): boolean {
    return this.send({
      type: "observer_start",
      version: OBSERVER_VERSION,
      session_id: sessionId,
      revision,
    });
  }

  sendObserverFrame(sessionId: string, content: string): boolean {
    return this.send({
      type: "observer_frame",
      version: OBSERVER_VERSION,
      session_id: sessionId,
      content,
    });
  }

  stopObserver(sessionId: string): boolean {
    return this.send({
      type: "observer_stop",
      version: OBSERVER_VERSION,
      session_id: sessionId,
    });
  }

  private send(payload: Record<string, unknown>): boolean {
    if (!this.isConnected()) return false;
    try {
      this.socket!.send(JSON.stringify(payload));
      return true;
    } catch {
      return false;
    }
  }

  private handleMessage(raw: unknown): void {
    let data: any;
    try {
      data = JSON.parse(String(raw));
    } catch {
      this.emit({
        type: "diagnostic",
        message: "忽略了无法解析的 WebSocket 消息",
      });
      return;
    }
    if (!data || typeof data.type !== "string") {
      this.emit({
        type: "diagnostic",
        message: "忽略了格式不完整的 WebSocket 消息",
      });
      return;
    }
    switch (data.type) {
      case "observer_capabilities":
      case "observer_started":
      case "observer_stopped":
      case "observer_result":
      case "observer_error": {
        const event = parseObserverEvent(data);
        if (event) {
          for (const listener of this.observerListeners) listener(event);
        }
        break;
      }
      case "user_input":
        this.emit({ type: "user_input", content: String(data.content || "") });
        break;
      case "trace_event":
        this.emit({ type: "trace_event", event: data });
        break;
      case "control_lease_confirmation_required": {
        const request = parseLeaseRequest(data);
        if (!request) {
          this.emit({
            type: "diagnostic",
            message: "忽略了格式不完整的连续控制授权请求",
          });
          break;
        }
        this.emit({ type: "control_lease_confirmation_required", request });
        break;
      }
      case "control_event": {
        const event = parseControlEvent(data);
        if (!event) {
          this.emit({
            type: "diagnostic",
            message: "忽略了未知或格式不完整的控制事件",
          });
          break;
        }
        this.emit({ type: "control_event", event });
        break;
      }
      case "tool_confirmation_required":
        if (
          typeof data.confirmation_id !== "string" ||
          !data.confirmation_id ||
          typeof data.tool !== "string" ||
          !data.tool ||
          typeof data.expires_at !== "string"
        ) {
          this.emit({
            type: "diagnostic",
            message: "忽略了格式不完整的工具确认请求",
          });
          break;
        }
        this.emit({
          type: "tool_confirmation_required",
          request: {
            confirmationId: data.confirmation_id,
            tool: data.tool,
            action: String(data.action || "execute"),
            riskLevel: ["low", "medium", "high"].includes(data.risk_level)
              ? data.risk_level
              : "medium",
            access: Array.isArray(data.access)
              ? data.access.map((item: unknown) => String(item)).slice(0, 8)
              : [],
            target:
              typeof data.target === "string"
                ? data.target.slice(0, 160)
                : undefined,
            proposalId:
              typeof data.proposal_id === "string"
                ? data.proposal_id.slice(0, 128)
                : undefined,
            actionPreview: Array.isArray(data.action_preview)
              ? data.action_preview
                  .filter(
                    (item: unknown) =>
                      item !== null &&
                      typeof item === "object" &&
                      typeof (item as Record<string, unknown>).type ===
                        "string",
                  )
                  .slice(0, 5)
                  .map((item: Record<string, unknown>) => ({
                    type: String(item.type).slice(0, 40),
                    x: typeof item.x === "number" ? item.x : undefined,
                    y: typeof item.y === "number" ? item.y : undefined,
                    button:
                      typeof item.button === "string"
                        ? item.button.slice(0, 20)
                        : undefined,
                    clicks:
                      typeof item.clicks === "number" ? item.clicks : undefined,
                    scrollDelta:
                      typeof item.scroll_delta === "number"
                        ? item.scroll_delta
                        : undefined,
                    key:
                      typeof item.key === "string"
                        ? item.key.slice(0, 40)
                        : undefined,
                    durationMs:
                      typeof item.duration_ms === "number"
                        ? item.duration_ms
                        : undefined,
                    textLength:
                      typeof item.text_length === "number"
                        ? item.text_length
                        : undefined,
                  }))
              : [],
            expectedChange:
              typeof data.expected_change === "string"
                ? data.expected_change.slice(0, 300)
                : undefined,
            confidence:
              typeof data.confidence === "number" &&
              Number.isFinite(data.confidence)
                ? Math.max(0, Math.min(1, data.confidence))
                : undefined,
            message: String(data.message || "Echo 请求执行受保护工具"),
            expiresAt: data.expires_at,
          },
        });
        break;
      case "tool_confirmation_error":
        this.emit({
          type: "tool_confirmation_error",
          errorType: String(data.error_type || "confirmation_error"),
          message: String(data.message || "工具确认处理失败"),
        });
        break;
      case "chunk":
        this.handleChunk(String(data.content || ""));
        break;
      case "done":
        this.flushBuffer();
        this.chunkActive = false;
        this.emit({ type: "assistant_done" });
        break;
      case "audio_stream":
        this.emit({
          type: "audio_stream",
          sequenceId: Number(data.sequence_id || 0),
          content: String(data.content || ""),
        });
        break;
      case "audio":
        this.emit({ type: "audio", content: String(data.content || "") });
        break;
      case "error":
        this.flushBuffer();
        this.chunkActive = false;
        this.emit({
          type: "error",
          message: String(data.content || "未知错误"),
          service: boundedString(data.service, 60),
          errorType: boundedString(data.error_type, 120),
          retryable: data.retryable === true,
          partial: data.partial === true,
        });
        break;
      case "warning":
        this.emit({
          type: "service_warning",
          message: String(data.content || data.message || "服务暂时不可用"),
          service: boundedString(data.service, 60),
          errorType: boundedString(data.error_type, 120),
        });
        break;
      default:
        if (data.type.startsWith("observer_")) break;
        this.emit({
          type: "diagnostic",
          message: `忽略了未知事件：${data.type}`,
        });
    }
  }

  private handleChunk(content: string): void {
    if (!this.chunkActive) {
      this.chunkActive = true;
      this.textBuffer = "";
      this.emit({ type: "assistant_start" });
    }
    this.textBuffer += content;
    const emotionPattern = /\[emotion:\s*([^\x5b\x5d]+?)\]/i;
    let match = this.textBuffer.match(emotionPattern);
    while (match) {
      const index = match.index || 0;
      if (index > 0)
        this.emit({
          type: "assistant_chunk",
          content: this.textBuffer.slice(0, index),
        });
      this.emit({ type: "emotion", emotion: match[1].trim() });
      this.textBuffer = this.textBuffer.slice(index + match[0].length);
      match = this.textBuffer.match(emotionPattern);
    }
    const lastOpen = this.textBuffer.lastIndexOf("[");
    const tail = lastOpen >= 0 ? this.textBuffer.slice(lastOpen) : "";
    const incompleteTag =
      lastOpen >= 0 &&
      ("[emotion:".startsWith(tail) || tail.startsWith("[emotion:"));
    const flushAt = incompleteTag ? lastOpen : this.textBuffer.length;
    if (flushAt > 0) {
      this.emit({
        type: "assistant_chunk",
        content: this.textBuffer.slice(0, flushAt),
      });
      this.textBuffer = this.textBuffer.slice(flushAt);
    }
  }

  private flushBuffer(): void {
    if (this.textBuffer)
      this.emit({ type: "assistant_chunk", content: this.textBuffer });
    this.textBuffer = "";
  }
}
