import type { NormalizedServerAddress } from "../types/settings";

export function normalizeServerAddress(value: string): NormalizedServerAddress {
  const raw = (value || "127.0.0.1:18000").trim().replace(/\/+$/, "");
  const withProtocol = /^https?:\/\//i.test(raw) ? raw : `http://${raw}`;
  const url = new URL(withProtocol);
  return {
    baseUrl: url.origin,
    wsBaseUrl: `${url.protocol === "https:" ? "wss:" : "ws:"}//${url.host}`,
  };
}

function authHeaders(accessToken: string, adminToken = ""): HeadersInit {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (accessToken) headers["X-Access-Token"] = accessToken;
  if (adminToken) headers["X-Admin-Token"] = adminToken;
  return headers;
}

export async function fetchRuntimeConfig(
  serverAddress: string,
  accessToken: string,
  adminToken = "",
): Promise<Record<string, any>> {
  const { baseUrl } = normalizeServerAddress(serverAddress);
  const response = await fetch(`${baseUrl}/runtime-config`, {
    headers: authHeaders(accessToken, adminToken),
  });
  if (!response.ok)
    throw new Error(`读取运行配置失败（HTTP ${response.status}）`);
  return response.json();
}

export async function updateRuntimeConfig(
  serverAddress: string,
  payload: Record<string, unknown>,
  accessToken: string,
  adminToken = "",
): Promise<void> {
  const { baseUrl } = normalizeServerAddress(serverAddress);
  const response = await fetch(`${baseUrl}/runtime-config`, {
    method: "POST",
    headers: authHeaders(accessToken, adminToken),
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `保存运行配置失败（HTTP ${response.status}）`);
  }
}
