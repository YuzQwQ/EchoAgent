import type { AgentClient } from "./agentClient";
import { desktop } from "./electronBridge";

export class ScreenObserver {
  private stream: MediaStream | null = null;
  private video: HTMLVideoElement | null = null;
  private timer: number | null = null;
  private previous: Uint8ClampedArray | null = null;
  private lastSend = 0;

  constructor(
    private readonly client: AgentClient,
    private readonly getGameName: () => string,
  ) {}

  async start(): Promise<void> {
    if (this.stream) return;
    const sourceId = await desktop.getScreenSourceId();
    if (!sourceId) throw new Error("没有找到可观察的屏幕");
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {
        // Electron desktop capture constraints are Chromium extensions.
        mandatory: {
          chromeMediaSource: "desktop",
          chromeMediaSourceId: sourceId,
          maxWidth: 1920,
          maxHeight: 1080,
        },
      } as MediaTrackConstraints,
    });
    this.video = document.createElement("video");
    this.video.srcObject = this.stream;
    await this.video.play();
    this.schedule(150);
  }

  stop(): void {
    if (this.timer !== null) window.clearTimeout(this.timer);
    this.timer = null;
    this.stream?.getTracks().forEach((track) => track.stop());
    this.stream = null;
    this.video = null;
    this.previous = null;
  }

  private schedule(delay: number): void {
    this.timer = window.setTimeout(() => this.analyze(), delay);
  }

  private analyze(): void {
    if (!this.video || this.video.readyState < 2) {
      this.schedule(200);
      return;
    }
    const sample = document.createElement("canvas");
    sample.width = 160;
    sample.height = 90;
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
        if (Math.abs(current[index] - this.previous[index]) > 25) changed += 1;
      }
    }
    const ratio = this.previous ? changed / (current.length / 16) : 0;
    this.previous = new Uint8ClampedArray(current);
    const now = performance.now();
    const eventType = ratio >= 0.03 ? "strong" : ratio >= 0.01 ? "medium" : "";
    const minInterval = eventType === "strong" ? 800 : 2500;
    if (eventType && now - this.lastSend >= minInterval) {
      const frame = this.captureFrame();
      if (
        frame &&
        this.client.sendObserverFrame(frame, eventType, this.getGameName())
      )
        this.lastSend = now;
    }
    this.schedule(ratio < 0.003 ? 250 : 100);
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
