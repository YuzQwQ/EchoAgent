import type { AgentClient } from "./agentClient";
import { desktop, type CaptureSource } from "./electronBridge";
import type {
  ObservationNotice,
  ObserverCapabilities,
  ObserverProtocolEvent,
} from "../types/messages";
import policy from "../../../shared/observer-policy.json";

export type ObserverRoute = ObserverCapabilities & { backendOrigin: string };
type ReadyRoute = Extract<ObserverRoute, { available: true }>;
type ObserverSession = { id: string; route: ReadyRoute; active: boolean };

const OBSERVER_TIMEOUT_MS = 4_000;
const VERIFY_INTERVAL_MS = 15_000;
const DESTINATION_CHANGED = "观察画面的接收方已变更，请重新确认窗口和接收方。";
const NOT_CONNECTED = "后端连接不可用，无法开始观察。";
const CANCELLED = "观察确认已取消。";

export class ScreenObserver {
  private stream: MediaStream | null = null;
  private video: HTMLVideoElement | null = null;
  private timer: number | null = null;
  private previous: Uint8ClampedArray | null = null;
  private lastSend = 0;
  private generation = 0;
  private verificationTimer: number | null = null;
  private route: ReadyRoute | null = null;
  private session: ObserverSession | null = null;
  private pendingCapabilities: {
    requestId: string;
    backendOrigin: string;
    timer: number;
    promise: Promise<ObserverRoute>;
    resolve: (route: ObserverRoute) => void;
    reject: (error: Error) => void;
  } | null = null;
  private pendingStart: {
    timer: number;
    resolve: () => void;
    reject: (error: Error) => void;
  } | null = null;
  private readonly unsubscribeObserver: () => void;

  constructor(
    private readonly client: AgentClient,
    private readonly onState: (source: CaptureSource | null) => void = () => {},
    private readonly onNotice: (
      notice: ObservationNotice | null,
    ) => void = () => {},
    private readonly onDestinationInvalidated: (
      message: string,
    ) => void = () => {},
  ) {
    this.unsubscribeObserver = client.subscribeObserver((event) =>
      this.handleObserverEvent(event),
    );
  }

  getCapabilities(): Promise<ObserverRoute> {
    if (this.pendingCapabilities) return this.pendingCapabilities.promise;
    const backendOrigin = this.client.connectedServerOrigin();
    if (!backendOrigin) return Promise.reject(new Error(NOT_CONNECTED));
    const requestId = window.crypto.randomUUID();
    let resolve!: (route: ObserverRoute) => void;
    let reject!: (error: Error) => void;
    const promise = new Promise<ObserverRoute>((accept, deny) => {
      resolve = accept;
      reject = deny;
    });
    this.pendingCapabilities = {
      backendOrigin,
      requestId,
      promise,
      resolve,
      reject,
      timer: window.setTimeout(() => {
        this.route = null;
        this.cancelCapabilities(
          "后端未确认新版观察协议。请检查后端版本后重试。",
        );
      }, OBSERVER_TIMEOUT_MS),
    };
    if (!this.client.requestObserverCapabilities(requestId))
      this.cancelCapabilities(NOT_CONNECTED);
    return promise;
  }

  private cancelCapabilities(message: string): void {
    const pending = this.pendingCapabilities;
    if (!pending) return;
    this.pendingCapabilities = null;
    window.clearTimeout(pending.timer);
    pending.reject(new Error(message));
  }

  private waitForStart(session: ObserverSession): Promise<void> {
    return new Promise((resolve, reject) => {
      this.pendingStart = {
        resolve,
        reject,
        timer: window.setTimeout(
          () => this.finishStart("后端未确认观察授权，请重新确认后重试。"),
          OBSERVER_TIMEOUT_MS,
        ),
      };
      if (!this.client.startObserver(session.id, session.route.revision))
        this.finishStart(NOT_CONNECTED);
    });
  }

  private finishStart(message?: string): void {
    const pending = this.pendingStart;
    if (!pending) return;
    this.pendingStart = null;
    window.clearTimeout(pending.timer);
    if (message) pending.reject(new Error(message));
    else pending.resolve();
  }

  private handleObserverEvent(event: ObserverProtocolEvent): void {
    if (event.type === "observer_capabilities") {
      const pending = this.pendingCapabilities;
      if (event.requestId !== pending?.requestId) return;
      const route = {
        ...event.capabilities,
        backendOrigin: pending.backendOrigin,
      };
      const sessionRoute = this.session?.route;
      if (
        sessionRoute &&
        (!route.available ||
          route.destination !== sessionRoute.destination ||
          route.revision !== sessionRoute.revision)
      ) {
        this.invalidateDestination(DESTINATION_CHANGED);
        return;
      }
      this.pendingCapabilities = null;
      window.clearTimeout(pending.timer);
      this.route = route.available ? route : null;
      pending.resolve(route);
      return;
    }
    const session = this.session;
    if (!session || session.id !== event.sessionId) return;
    if (event.type === "observer_started") {
      this.finishStart();
    } else if (event.type === "observer_result") {
      if (session.active)
        this.onNotice({ type: "result", content: event.content });
    } else if (event.type === "observer_stopped") {
      this.invalidateDestination("后端已停止观察，请重新确认后开始。");
    } else if (event.type === "observer_error") {
      if (
        event.errorType === "configuration_changed" ||
        event.errorType === "destination_changed"
      ) {
        this.invalidateDestination(DESTINATION_CHANGED);
      } else if (
        !session.active ||
        event.errorType === "unavailable" ||
        event.errorType === "invalid_request"
      ) {
        this.invalidateDestination("后端无法继续观察，请重新确认后开始。");
      } else {
        this.onNotice({ type: "error", content: "暂时无法分析当前画面。" });
      }
    }
  }

  private invalidateDestination(message: string): void {
    this.route = null;
    this.cancelCapabilities(message);
    this.stop();
    this.onDestinationInvalidated(message);
    this.onNotice({ type: "error", content: message });
  }

  invalidateConnection(): void {
    this.route = null;
    this.stop();
    this.onDestinationInvalidated("后端连接已变化，请重新确认接收方。");
  }

  dispose(): void {
    this.stop();
    this.unsubscribeObserver();
  }

  async start(
    source?: CaptureSource,
    confirmedRevision?: string,
  ): Promise<void> {
    if (!source || source.kind !== "window" || !source.instanceId)
      throw new Error("请先选择身份可以确认的窗口");
    if (source.permission === "blocked") throw new Error("所选窗口已禁止观察");
    if (source.status === "minimized" || source.status === "unavailable")
      throw new Error("所选窗口目前不可观察。");
    const route = this.route;
    if (
      !route ||
      route.revision !== confirmedRevision ||
      route.backendOrigin !== this.client.connectedServerOrigin()
    )
      throw new Error("请先确认当前的后端和视觉服务。");
    this.stop();
    const generation = this.generation;
    try {
      const selected = await desktop.selectCaptureSource(
        source.id,
        source.instanceId,
      );
      if (generation !== this.generation) return;
      if (
        !selected ||
        selected.id !== source.id ||
        selected.instanceId !== source.instanceId ||
        !selected.observationSessionId
      )
        throw new Error("所选窗口已不可用，请刷新清单后重新选择");
      const stream = await navigator.mediaDevices.getDisplayMedia({
        audio: false,
        video: { width: { max: 1920 }, height: { max: 1080 } },
      });
      if (generation !== this.generation) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      this.stream = stream;
      this.video = document.createElement("video");
      this.video.muted = true;
      this.video.srcObject = stream;
      stream.getTracks().forEach((track) =>
        track.addEventListener(
          "ended",
          () => {
            if (generation === this.generation) this.stop();
          },
          { once: true },
        ),
      );
      await this.video.play();
      if (generation !== this.generation) return;
      if (
        this.route?.revision !== route.revision ||
        this.route?.destination !== route.destination ||
        route.backendOrigin !== this.client.connectedServerOrigin()
      )
        throw new Error("后端或接收方已变化，请重新确认。");
      const session = {
        id: selected.observationSessionId,
        route,
        active: false,
      };
      this.session = session;
      await this.waitForStart(session);
      if (generation !== this.generation) return;
      session.active = true;
      this.onState(selected);
      if (generation !== this.generation) return;
      this.schedule(150);
      this.scheduleVerification(generation);
    } catch (error) {
      if (generation !== this.generation) return;
      this.stop();
      throw error;
    }
  }

  stop(): void {
    this.generation += 1;
    const session = this.session;
    this.session = null;
    this.cancelCapabilities(CANCELLED);
    this.finishStart(CANCELLED);
    if (this.timer !== null) window.clearTimeout(this.timer);
    this.timer = null;
    if (this.verificationTimer !== null)
      window.clearTimeout(this.verificationTimer);
    this.verificationTimer = null;
    const stream = this.stream;
    this.stream = null;
    stream?.getTracks().forEach((track) => track.stop());
    if (this.video) this.video.srcObject = null;
    this.video = null;
    this.previous = null;
    this.lastSend = 0;
    this.onState(null);
    this.onNotice(null);
    if (session) this.client.stopObserver(session.id);
    void desktop.revokeCaptureSource().catch(() => {});
  }

  private scheduleVerification(generation: number): void {
    this.verificationTimer = window.setTimeout(
      () => void this.verifyDestination(generation),
      VERIFY_INTERVAL_MS,
    );
  }

  private async verifyDestination(generation: number): Promise<void> {
    if (generation !== this.generation || !this.session?.active) return;
    try {
      await this.getCapabilities();
      if (generation === this.generation) this.scheduleVerification(generation);
    } catch {
      if (generation === this.generation)
        this.invalidateDestination("无法确认观察接收方，观察已停止。");
    }
  }

  private schedule(delay: number): void {
    this.timer = window.setTimeout(() => this.analyze(), delay);
  }

  private analyze(): void {
    const session = this.session;
    if (!session?.active || !this.stream || !this.video) return;
    if (!this.client.isConnected()) {
      this.invalidateConnection();
      return;
    }
    if (this.video.readyState < 2) {
      this.schedule(200);
      return;
    }
    const sample = document.createElement("canvas");
    sample.width = policy.analysis_width;
    sample.height = policy.analysis_height;
    const context = sample.getContext("2d", { willReadFrequently: true });
    if (!context) {
      this.schedule(250);
      return;
    }
    context.drawImage(this.video, 0, 0, sample.width, sample.height);
    const current = context.getImageData(
      0,
      0,
      sample.width,
      sample.height,
    ).data;
    let changed = 0;
    if (this.previous) {
      for (let index = 0; index < current.length; index += 16) {
        if (
          Math.abs(current[index] - this.previous[index]) >
          policy.pixel_diff_threshold
        )
          changed += 1;
      }
    }
    const firstFrame = !this.previous;
    const ratio = firstFrame ? 0 : changed / (current.length / 16);
    this.previous = new Uint8ClampedArray(current);
    const now = performance.now();
    const eventType =
      ratio >= policy.change_strong
        ? "strong"
        : ratio >= policy.change_medium
          ? "medium"
          : "";
    const minInterval =
      eventType === "strong"
        ? policy.strong_min_interval_ms
        : policy.min_interval_ms;
    if (firstFrame || (eventType && now - this.lastSend >= minInterval)) {
      const frame = this.captureFrame();
      if (frame && this.client.sendObserverFrame(session.id, frame))
        this.lastSend = now;
    }
    this.schedule(ratio < policy.change_light ? 250 : 100);
  }

  private captureFrame(): string | null {
    if (!this.video?.videoWidth || !this.video.videoHeight) return null;
    const scale = Math.min(
      1,
      1280 / this.video.videoWidth,
      720 / this.video.videoHeight,
    );
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(this.video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(this.video.videoHeight * scale));
    const context = canvas.getContext("2d");
    if (!context) return null;
    context.drawImage(this.video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.7);
  }
}
