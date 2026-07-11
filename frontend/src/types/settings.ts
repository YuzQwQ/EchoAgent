export interface EchoSettings {
  serverAddress: string;
  observerMode: "general" | "terraria";
  accessToken: string;
  adminToken: string;
  workspaceRoot: string;
}

export interface NormalizedServerAddress {
  baseUrl: string;
  wsBaseUrl: string;
}
