export type MessageRole = "user" | "assistant" | "system";

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  createdAt: string;
  state: "sending" | "streaming" | "complete" | "failed";
}

export interface TraceEvent {
  type: "trace_event";
  trace_id?: string;
  event: string;
  level?: "debug" | "info" | "warning" | "error";
  timestamp?: string;
  message?: string;
  tool?: string;
  action?: string;
  ok?: boolean;
  path?: string;
  content_preview?: string;
  error_type?: string;
  model?: string;
  round?: number;
  tool_calls_count?: number;
  elapsed_ms?: number;
  [key: string]: unknown;
}

export interface ToolConfirmationRequest {
  confirmationId: string;
  tool: string;
  action: string;
  riskLevel: "low" | "medium" | "high";
  access: string[];
  target?: string;
  message: string;
  expiresAt: string;
}

export type AgentEvent =
  | { type: "connected" }
  | { type: "disconnected" }
  | { type: "user_input"; content: string }
  | { type: "assistant_start" }
  | { type: "assistant_chunk"; content: string }
  | { type: "assistant_done" }
  | { type: "emotion"; emotion: string }
  | { type: "trace_event"; event: TraceEvent }
  | { type: "tool_confirmation_required"; request: ToolConfirmationRequest }
  | {
      type: "tool_confirmation_error";
      errorType: string;
      message: string;
    }
  | { type: "audio_stream"; sequenceId: number; content: string }
  | { type: "audio"; content: string }
  | { type: "error"; message: string }
  | { type: "diagnostic"; message: string };
