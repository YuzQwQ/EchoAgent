import type { AgentEvent } from "../types/messages";
import { normalizeServerAddress } from "./runtimeConfig";

export interface AgentClientOptions {
  getServerAddress: () => string;
  getAccessToken: () => string;
  getAdminToken: () => string;
}

type Listener = (event: AgentEvent) => void;

export class AgentClient {
  private socket: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private manuallyClosed = false;
  private listeners = new Set<Listener>();
  private textBuffer = "";
  private chunkActive = false;

  constructor(private readonly options: AgentClientOptions) {}

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private emit(event: AgentEvent): void {
    for (const listener of this.listeners) listener(event);
  }

  private async fetchTicket(baseUrl: string): Promise<string | null> {
    const accessToken = this.options.getAccessToken().trim();
    const adminToken = this.options.getAdminToken().trim();
    if (!accessToken && !adminToken) return null;
    const headers: Record<string, string> = {};
    if (accessToken) headers["X-Access-Token"] = accessToken;
    if (adminToken) headers["X-Admin-Token"] = adminToken;
    try {
      const response = await fetch(`${baseUrl}/auth/ws-ticket`, {
        method: "POST",
        headers,
      });
      if (!response.ok) return null;
      return (await response.json())?.ticket || null;
    } catch {
      return null;
    }
  }

  async connect(): Promise<void> {
    this.manuallyClosed = false;
    if (this.reconnectTimer !== null) window.clearTimeout(this.reconnectTimer);
    const normalized = normalizeServerAddress(this.options.getServerAddress());
    const url = new URL(`${normalized.wsBaseUrl}/ws/chat`);
    const accessToken = this.options.getAccessToken().trim();
    const adminToken = this.options.getAdminToken().trim();
    const ticket = await this.fetchTicket(normalized.baseUrl);
    if (ticket) url.searchParams.set("ticket", ticket);
    else if (accessToken) url.searchParams.set("access_token", accessToken);
    else if (adminToken) url.searchParams.set("admin_token", adminToken);

    this.socket?.close();
    const socket = new WebSocket(url.toString());
    this.socket = socket;
    socket.onopen = () => this.emit({ type: "connected" });
    socket.onmessage = (message) => this.handleMessage(message.data);
    socket.onerror = () =>
      this.emit({ type: "diagnostic", message: "WebSocket 连接异常" });
    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.emit({ type: "disconnected" });
      if (!this.manuallyClosed) {
        this.reconnectTimer = window.setTimeout(
          () => void this.connect(),
          3000,
        );
      }
    };
  }

  disconnect(): void {
    this.manuallyClosed = true;
    if (this.reconnectTimer !== null) window.clearTimeout(this.reconnectTimer);
    this.socket?.close();
    this.socket = null;
  }

  isConnected(): boolean {
    return this.socket?.readyState === WebSocket.OPEN;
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

  sendImage(content: string, extra: Record<string, unknown> = {}): boolean {
    return this.send({ type: "image", content, ...extra });
  }

  sendAudio(content: string, enableTts: boolean): boolean {
    return this.send({ type: "audio", content, enable_tts: enableTts });
  }

  sendObserverFrame(
    content: string,
    eventType: string,
    gameName: string,
  ): boolean {
    return this.send({
      type: "image",
      content,
      mode: "observer",
      event_type: eventType,
      game_context: { name: gameName },
    });
  }

  private send(payload: Record<string, unknown>): boolean {
    if (!this.isConnected()) return false;
    this.socket!.send(JSON.stringify(payload));
    return true;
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
      case "user_input":
        this.emit({ type: "user_input", content: String(data.content || "") });
        break;
      case "trace_event":
        this.emit({ type: "trace_event", event: data });
        break;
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
        this.chunkActive = false;
        this.emit({
          type: "error",
          message: String(data.content || "未知错误"),
        });
        break;
      default:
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
