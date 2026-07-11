import type { AgentClient } from "./agentClient";

export class VoiceRecorder {
  private recorder: any = null;
  private recording = false;
  private startedAt = 0;

  constructor(
    private readonly client: AgentClient,
    private readonly getTtsEnabled: () => boolean,
  ) {}

  async start(): Promise<boolean> {
    if (this.recording || !this.client.isConnected() || !window.WavRecorder)
      return false;
    this.recorder ||= new window.WavRecorder();
    this.recording = true;
    this.startedAt = Date.now();
    try {
      await this.recorder.start();
      return true;
    } catch {
      this.recording = false;
      return false;
    }
  }

  async stop(): Promise<boolean> {
    if (!this.recording || !this.recorder) return false;
    this.recording = false;
    const blob = await this.recorder.stop();
    if (Date.now() - this.startedAt < 500) return false;
    const content = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(blob);
    });
    return this.client.sendAudio(content, this.getTtsEnabled());
  }
}
