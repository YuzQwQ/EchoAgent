export type TaskStatus =
  | "queued"
  | "running"
  | "waiting_confirmation"
  | "completed"
  | "failed"
  | "cancelled";

export interface TaskConfirmation {
  confirmation_id: string;
  tool?: string;
  action?: string;
  risk_level?: string;
  access?: string[];
  target?: string;
  message?: string;
  expires_at?: string;
}

export interface OneShotTask {
  id: string;
  title: string;
  status: TaskStatus;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
  prompt?: string;
  prompt_preview: string;
  result: string;
  result_truncated: boolean;
  error: string;
  error_type: string | null;
  activity: string;
  confirmation: TaskConfirmation | null;
  cancel_requested: boolean;
}

export interface TaskListResponse {
  ok: boolean;
  enabled: boolean;
  tasks: OneShotTask[];
}

export interface TaskResponse {
  ok: boolean;
  task: OneShotTask;
}

export interface TaskCreatePayload {
  title?: string;
  prompt: string;
}
