interface AudioChunk {
  id: number;
  content: string;
}

export class AudioPlayer {
  private queue: AudioChunk[] = [];
  private nextId = 0;
  private playing = false;
  private current: HTMLAudioElement | null = null;

  reset(): void {
    this.current?.pause();
    this.current = null;
    this.queue = [];
    this.nextId = 0;
    this.playing = false;
    window.dispatchEvent(new Event("echo-lipsync-stop"));
  }

  enqueue(id: number, content: string): void {
    this.queue.push({ id, content });
    this.queue.sort((left, right) => left.id - right.id);
    void this.playNext();
  }

  playSingle(content: string): void {
    this.reset();
    this.enqueue(0, content);
  }

  private async playNext(): Promise<void> {
    if (this.playing || this.queue[0]?.id !== this.nextId) return;
    const chunk = this.queue.shift();
    if (!chunk) return;
    this.nextId += 1;
    this.playing = true;
    const audio = new Audio(`data:audio/wav;base64,${chunk.content}`);
    this.current = audio;
    audio.onloadedmetadata = () =>
      window.dispatchEvent(
        new CustomEvent("echo-lipsync-start", { detail: audio.duration }),
      );
    const finish = () => {
      this.playing = false;
      this.current = null;
      window.dispatchEvent(new Event("echo-lipsync-stop"));
      void this.playNext();
    };
    audio.onended = finish;
    audio.onerror = finish;
    try {
      await audio.play();
    } catch {
      finish();
    }
  }
}
