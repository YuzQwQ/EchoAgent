export type ShellMode = "daily" | "workbench";

export interface TraceWindowPayload {
  events: unknown[];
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
  getScreenSourceId(): Promise<string | null>;
  openMotionWindow(motions: unknown[]): void;
  onGlobalMouseMove(
    listener: (point: Record<string, number>) => void,
  ): () => void;
  onTraceWindowReady(listener: () => void): () => void;
  onTraceWindowClosed(listener: () => void): () => void;
  onTraceWindowClearRequest(listener: () => void): () => void;
  onTraceEvents(listener: (payload: TraceWindowPayload) => void): () => void;
  traceWindowReady(): void;
  requestTraceClear(): void;
  onInitMotions(
    listener: (motions: Record<string, unknown[]>) => void,
  ): () => void;
  onPlayMotion(
    listener: (motion: { group: string; index: number; name?: string }) => void,
  ): () => void;
  triggerMotion(motion: { group: string; index: number; name?: string }): void;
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
  async getScreenSourceId() {
    return null;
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
  onTraceEvents() {
    return () => {};
  },
  traceWindowReady() {},
  requestTraceClear() {},
  onInitMotions() {
    return () => {};
  },
  onPlayMotion() {
    return () => {};
  },
  triggerMotion() {},
};

export const desktop = window.echoDesktop || browserFallback;
