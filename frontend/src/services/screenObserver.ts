import type { AgentClient } from "./agentClient";
import { desktop, type CaptureSource } from "./electronBridge";
import policy from "../../../shared/observer-policy.json";

export class ScreenObserver {
  private stream: MediaStream | null = null;
  private video: HTMLVideoElement | null = null;
  private timer: number | null = null;
  private previous: Uint8ClampedArray | null = null;
  private lastSend = 0;
  private generation = 0;
  private sourceIdentity = "";

  constructor(
    private readonly client: AgentClient,
    private readonly getGameName: () => string,
    private readonly onState: (source: CaptureSource | null) => void = () => {},
  ) {}

  async start(source?: CaptureSource): Promise<void> {
    if (!source) throw new Error("请先选择要观察的窗口或显示器");
    this.stop();
    const generation = this.generation;
    try {
      const selected = await desktop.selectCaptureSource(source.id);
      if (generation !== this.generation) return;
      if (!selected) throw new Error("所选来源已不可用，请重新选择");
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
      this.sourceIdentity = `${selected.id}:${generation}`;
      this.onState(selected);
      this.schedule(150);
    } catch (error) {
      if (generation !== this.generation) return;
      this.stop();
      throw error;
    }
  }

  stop(): void {
    this.client.resetObserver?.();
    this.sourceIdentity = "";
    this.generation += 1;
    if (this.timer !== null) window.clearTimeout(this.timer);
    this.timer = null;
    const stream = this.stream;
    this.stream = null;
    stream?.getTracks().forEach((track) => track.stop());
    if (this.video) this.video.srcObject = null;
    this.video = null;
    this.previous = null;
    this.lastSend = 0;
    this.onState(null);
    void desktop.revokeCaptureSource().catch(() => {});
  }

  private schedule(delay: number): void {
    this.timer = window.setTimeout(() => this.analyze(), delay);
  }

  private analyze(): void {
    if (!this.stream || !this.video) return;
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
    const ratio = this.previous ? changed / (current.length / 16) : 0;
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
    if (eventType && now - this.lastSend >= minInterval) {
      const frame = this.captureFrame();
      if (
        frame &&
        this.client.sendObserverFrame(
          frame,
          eventType,
          this.getGameName(),
          this.sourceIdentity,
        )
      )
        this.lastSend = now;
    }
    this.schedule(ratio < policy.change_light ? 250 : 100);
  }

  private captureFrame(): string | null {
    if (!this.video) return null;
    const scale = Math.min(
      1,
      1280 / this.video.videoWidth,
      720 / this.video.videoHeight,
    );
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(this.video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(this.video.videoHeight * scale));
    canvas
      .getContext("2d")
      ?.drawImage(this.video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.7);
  }
}
