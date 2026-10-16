import type { EchoSettings } from "../types/settings";

const keys = {
  serverAddress: "echo_server_address",
  observerMode: "echo_observer_mode",
  accessToken: "echo_access_token",
  adminToken: "echo_admin_token",
} as const;

export function queryDefaults(): Partial<EchoSettings> {
  const params = new URLSearchParams(window.location.search);
  return { serverAddress: params.get("server") || undefined };
}

export function loadSettings(): EchoSettings {
  const defaults = queryDefaults();
  const forceServer =
    new URLSearchParams(window.location.search).get("forceServer") === "1";
  return {
    serverAddress:
      (forceServer ? defaults.serverAddress : undefined) ||
      localStorage.getItem(keys.serverAddress) ||
      defaults.serverAddress ||
      "127.0.0.1:18000",
    observerMode:
      localStorage.getItem(keys.observerMode) === "terraria"
        ? "terraria"
        : "general",
    accessToken: localStorage.getItem(keys.accessToken) || "",
    adminToken: localStorage.getItem(keys.adminToken) || "",
    workspaceRoot: "",
  };
}

export function persistSettings(settings: EchoSettings): void {
  localStorage.setItem(keys.serverAddress, settings.serverAddress);
  localStorage.setItem(keys.observerMode, settings.observerMode);
  localStorage.setItem(keys.accessToken, settings.accessToken);
  if (settings.adminToken)
    localStorage.setItem(keys.adminToken, settings.adminToken);
}
