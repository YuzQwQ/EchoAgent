export type ShellMode = "daily" | "workbench";

export interface TraceWindowPayload {
  events: unknown[];
}

export interface CaptureSource {
  id: string;
  name: string;
  kind: "window" | "screen";
  status?:
    "foreground" | "background" | "minimized" | "unavailable" | "unknown";
  appName?: string;
  instanceId?: string;
  permission?: "unapproved" | "allowed" | "blocked";
  observationSessionId?: string;
}

export interface EchoTraceApi {
  onTraceEvents(listener: (payload: TraceWindowPayload) => void): () => void;
  ready(): void;
  requestTraceClear(): void;
}

export interface EchoDesktopApi {
  isElectron: boolean;
  setShellMode(mode: ShellMode): Promise<boolean>;
  selectWorkspaceDirectory(): Promise<string | null>;
  prepareVisualExecution(): Promise<boolean>;
  restoreVisualExecution(): Promise<boolean>;
  openTraceWindow(): Promise<boolean>;
  updateTraceWindow(payload: TraceWindowPayload): void;
  closeApp(): void;
  listCaptureSources(): Promise<CaptureSource[]>;
  selectCaptureSource(
    id: string,
    instanceId: string,
  ): Promise<CaptureSource | null>;
  setCaptureSourceBlocked(
    id: string,
    instanceId: string,
    blocked: boolean,
  ): Promise<boolean>;
  revokeCaptureSource(): Promise<boolean>;
  onCaptureRevoked(listener: () => void): () => void;
  openMotionWindow(motions: Record<string, unknown[]>): void;
  onGlobalMouseMove(
    listener: (point: Record<string, number>) => void,
  ): () => void;
  onTraceWindowReady(listener: () => void): () => void;
  onTraceWindowClosed(listener: () => void): () => void;
  onTraceWindowClearRequest(listener: () => void): () => void;
  onPlayMotion(
    listener: (motion: { group: string; index: number; name?: string }) => void,
  ): () => void;
}

const browserFallback: EchoDesktopApi = {
  isElectron: false,
  async setShellMode() {
    return false;
  },
  async selectWorkspaceDirectory() {
    return null;
  },
  async prepareVisualExecution() {
    return true;
  },
  async restoreVisualExecution() {
    return true;
  },
  async openTraceWindow() {
    return false;
  },
  updateTraceWindow() {},
  closeApp() {
    window.close();
  },
  async listCaptureSources() {
    return [];
  },
  async selectCaptureSource() {
    return null;
  },
  async setCaptureSourceBlocked() {
    return false;
  },
  async revokeCaptureSource() {
    return true;
  },
  onCaptureRevoked() {
    return () => {};
  },
  openMotionWindow() {},
  onGlobalMouseMove() {
    return () => {};
  },
  onTraceWindowReady() {
    return () => {};
  },
  onTraceWindowClosed() {
    return () => {};
  },
  onTraceWindowClearRequest() {
    return () => {};
  },
  onPlayMotion() {
    return () => {};
  },
};

export const desktop = window.echoDesktop || browserFallback;
