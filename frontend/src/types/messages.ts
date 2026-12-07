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
  proposalId?: string;
  actionPreview: ToolActionPreview[];
  expectedChange?: string;
  confidence?: number;
  message: string;
  expiresAt: string;
}

export interface ToolActionPreview {
  type: string;
  x?: number;
  y?: number;
  button?: string;
  clicks?: number;
  scrollDelta?: number;
  key?: string;
  durationMs?: number;
  textLength?: number;
}

export type ControlSessionState =
  | "awaiting_confirmation"
  | "running"
  | "paused"
  | "stopping"
  | "stopped"
  | "completed"
  | "failed";

export type ControlMutation =
  | "idle"
  | "requesting"
  | "approving"
  | "denying"
  | "pausing"
  | "resuming"
  | "stopping";

export interface ControlLeaseRequest {
  confirmationId: string;
  leaseRequestId: string;
  tool: "start_visual_control_session";
  target: string;
  runtimeMode: "chat";
  allowedActions: string[];
  allowedKeys: string[];
  allowedButtons: string[];
  durationSeconds: number;
  maxActions: number;
  maxCycles: number;
  cadenceMs: number;
  emergencyStop: string;
  message: string;
  expiresAt: string;
  visualSkillCount: number;
  visualSkillIds: string[];
  visualLearningEnabled: boolean;
}

export interface ControlActionSummary {
  type: string;
  x?: number;
  y?: number;
  button?: string;
  clicks?: number;
  scrollDelta?: number;
  key?: string;
  durationMs?: number;
}

export interface ControlHistoryEntry {
  cycle: number;
  sceneSummary: string;
  actions: ControlActionSummary[];
  expectedChange: string;
  outcome: string;
  success: boolean;
  errorType?: string;
}

export interface ControlSessionSnapshot {
  sessionId: string;
  leaseId: string;
  state: ControlSessionState;
  target: string;
  objective: string;
  cycleCount: number;
  actionCount: number;
  remainingActions: number;
  remainingCycles: number;
  expiresInSeconds: number;
  allowedActions: string[];
  allowedKeys: string[];
  allowedButtons: string[];
  pauseReason?: string;
  lastSceneSummary?: string;
  lastOutcome?: string;
  history: ControlHistoryEntry[];
  visualSkillCount: number;
  visualSkillIds: string[];
  visualLearningEnabled: boolean;
  controllable: boolean;
}

export type ControlEventName =
  | "control_lease_granted"
  | "control_session_started"
  | "control_session_paused"
  | "control_session_resumed"
  | "control_session_stopping"
  | "control_session_terminal"
  | "control_session_limit"
  | "control_session_completed"
  | "control_session_failed"
  | "control_frame_observed"
  | "control_action_proposed"
  | "control_action_executed"
  | "control_action_verified"
  | "control_visual_skills_selected"
  | "control_command_result"
  | "control_command_error"
  | "control_emergency_stop";

export interface ControlEvent {
  type: "control_event";
  event: ControlEventName;
  level: "debug" | "info" | "warning" | "error";
  timestamp?: string;
  message: string;
  sessionId?: string;
  leaseId?: string;
  state?: ControlSessionState;
  target?: string;
  objective?: string;
  cycleCount?: number;
  actionCount?: number;
  remainingActions?: number;
  remainingCycles?: number;
  expiresInSeconds?: number;
  allowedActions?: string[];
  allowedKeys?: string[];
  allowedButtons?: string[];
  pauseReason?: string;
  sceneSummary?: string;
  lastOutcome?: string;
  confidence?: number;
  actions?: ControlActionSummary[];
  success?: boolean;
  errorType?: string;
  command?: string;
  stopped?: boolean;
  history?: ControlHistoryEntry[];
  visualSkillCount?: number;
  visualSkillIds?: string[];
  visualLearningEnabled?: boolean;
}

export type ObserverCapabilities =
  | { available: true; destination: string; revision: string }
  | { available: false; destination: null; revision: null };

export type ObserverProtocolEvent =
  | {
      type: "observer_capabilities";
      requestId: string;
      capabilities: ObserverCapabilities;
    }
  | { type: "observer_started" | "observer_stopped"; sessionId: string }
  | {
      type: "observer_result";
      sessionId: string;
      content: string;
      category: string;
    }
  | { type: "observer_error"; sessionId: string; errorType: string };

export type ObservationNotice =
  { type: "result"; content: string } | { type: "error"; content: string };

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
      type: "control_lease_confirmation_required";
      request: ControlLeaseRequest;
    }
  | { type: "control_event"; event: ControlEvent }
  | {
      type: "tool_confirmation_error";
      errorType: string;
      message: string;
    }
  | { type: "audio_stream"; sequenceId: number; content: string }
  | { type: "audio"; content: string }
  | {
      type: "error";
      message: string;
      service?: string;
      errorType?: string;
      retryable?: boolean;
      partial?: boolean;
    }
  | {
      type: "service_warning";
      message: string;
      service?: string;
      errorType?: string;
    }
  | { type: "diagnostic"; message: string };
