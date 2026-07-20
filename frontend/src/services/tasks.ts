import { normalizeServerAddress } from "./runtimeConfig";
import type {
  TaskCreatePayload,
  TaskListResponse,
  TaskResponse,
} from "../types/tasks";

function authHeaders(accessToken = "", adminToken = ""): HeadersInit {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (accessToken) headers["X-Access-Token"] = accessToken;
  if (adminToken) headers["X-Admin-Token"] = adminToken;
  return headers;
}

async function responseError(
  response: Response,
  fallback: string,
): Promise<Error> {
  try {
    const payload = await response.json();
    const detail = payload?.detail;
    const message =
      (typeof detail === "object" && detail?.message) ||
      (typeof detail === "string" && detail) ||
      fallback;
    return new Error(message + " (HTTP " + response.status + ")");
  } catch {
    return new Error(fallback + " (HTTP " + response.status + ")");
  }
}

export async function fetchTasks(
  serverAddress: string,
  accessToken: string,
  adminToken = "",
): Promise<TaskListResponse> {
  const { baseUrl } = normalizeServerAddress(serverAddress);
  const response = await fetch(baseUrl + "/tasks", {
    headers: authHeaders(accessToken, adminToken),
  });
  if (!response.ok) throw await responseError(response, "读取任务失败");
  return response.json() as Promise<TaskListResponse>;
}

export async function createTask(
  serverAddress: string,
  payload: TaskCreatePayload,
  adminToken: string,
): Promise<TaskResponse> {
  const { baseUrl } = normalizeServerAddress(serverAddress);
  const response = await fetch(baseUrl + "/tasks", {
    method: "POST",
    headers: authHeaders("", adminToken),
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw await responseError(response, "创建任务失败");
  return response.json() as Promise<TaskResponse>;
}

export async function cancelTask(
  serverAddress: string,
  taskId: string,
  adminToken: string,
): Promise<TaskResponse> {
  const { baseUrl } = normalizeServerAddress(serverAddress);
  const response = await fetch(
    baseUrl + "/tasks/" + encodeURIComponent(taskId) + "/cancel",
    {
      method: "POST",
      headers: authHeaders("", adminToken),
    },
  );
  if (!response.ok) throw await responseError(response, "取消任务失败");
  return response.json() as Promise<TaskResponse>;
}

export async function resolveTaskConfirmation(
  serverAddress: string,
  taskId: string,
  confirmationId: string,
  approved: boolean,
  adminToken: string,
): Promise<TaskResponse> {
  const { baseUrl } = normalizeServerAddress(serverAddress);
  const response = await fetch(
    baseUrl + "/tasks/" + encodeURIComponent(taskId) + "/confirmation",
    {
      method: "POST",
      headers: authHeaders("", adminToken),
      body: JSON.stringify({
        confirmation_id: confirmationId,
        approved,
      }),
    },
  );
  if (!response.ok) throw await responseError(response, "提交确认失败");
  return response.json() as Promise<TaskResponse>;
}
