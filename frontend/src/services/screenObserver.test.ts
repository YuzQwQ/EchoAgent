import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AgentClient } from "./agentClient";
import { ScreenObserver } from "./screenObserver";

const bridge = vi.hoisted(() => ({
  getScreenSourceId: vi.fn(async () => "screen:first"),
  selectCaptureSource: vi.fn(),
  revokeCaptureSource: vi.fn(async () => true),
}));
vi.mock("./electronBridge", () => ({ desktop: bridge }));

const source = {
  id: "window:chosen:0",
  name: "Test Window",
  kind: "window" as const,
};
let track: EventTarget & { stop: ReturnType<typeof vi.fn> };
let media: ReturnType<typeof vi.fn>;
let observer: ScreenObserver;
let state: ReturnType<typeof vi.fn<(source: unknown) => void>>;
let play: ReturnType<typeof vi.spyOn>;
let resetObserver: ReturnType<typeof vi.fn>;
const stream = () => ({ getTracks: () => [track] }) as unknown as MediaStream;

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  track = Object.assign(new EventTarget(), { stop: vi.fn() });
  media = vi.fn(async () => stream());
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: {
      getUserMedia: media,
      getDisplayMedia: media,
    },
  });
  play = vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
  bridge.selectCaptureSource.mockResolvedValue(source);
  state = vi.fn<(source: unknown) => void>();
  resetObserver = vi.fn();
  observer = new ScreenObserver(
    { sendObserverFrame: vi.fn(), resetObserver } as unknown as AgentClient,
    () => "General",
    state,
  );
});
afterEach(() => {
  observer.stop();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("explicit observation consent", () => {
  it("never acquires media without selection", async () => {
    await expect(observer.start()).rejects.toThrow();
    expect(media).not.toHaveBeenCalled();
    expect(bridge.getScreenSourceId).not.toHaveBeenCalled();
  });
  it("authorizes only the chosen source and reports it active", async () => {
    await observer.start(source);
    expect(bridge.selectCaptureSource).toHaveBeenCalledWith(source.id);
    expect(media).toHaveBeenCalledWith(
      expect.objectContaining({ audio: false }),
    );
    expect(state).toHaveBeenLastCalledWith(source);
    observer.stop();
    expect(resetObserver).toHaveBeenCalledTimes(2); // start clears old context, then stop revokes it.
    expect(track.stop).toHaveBeenCalled();
    expect(state).toHaveBeenLastCalledWith(null);
    expect(vi.getTimerCount()).toBe(0);
  });
  it("refuses an unavailable source without fallback", async () => {
    bridge.selectCaptureSource.mockResolvedValue(null);
    await expect(observer.start(source)).rejects.toThrow();
    expect(media).not.toHaveBeenCalled();
  });
  it("stop during authorization cannot create a late stream", async () => {
    let resolve!: (value: typeof source) => void;
    bridge.selectCaptureSource.mockReturnValue(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const start = observer.start(source);
    observer.stop();
    resolve(source);
    await start;
    expect(media).not.toHaveBeenCalled();
    expect(state).not.toHaveBeenCalledWith(source);
  });
  it("stop during acquisition stops late tracks", async () => {
    let resolve!: (value: MediaStream) => void;
    media.mockReturnValue(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const start = observer.start(source);
    await Promise.resolve();
    observer.stop();
    resolve(stream());
    await start;
    expect(track.stop).toHaveBeenCalled();
    expect(state).not.toHaveBeenCalledWith(source);
    expect(vi.getTimerCount()).toBe(0);
  });
  it("playback failure releases all tracks", async () => {
    play.mockRejectedValue(new Error("play failed"));
    await expect(observer.start(source)).rejects.toThrow("play failed");
    expect(track.stop).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });
  it("stop during playback cannot reactivate capture", async () => {
    let resolve!: () => void;
    play.mockReturnValue(
      new Promise<void>((done) => {
        resolve = done;
      }),
    );
    const start = observer.start(source);
    await Promise.resolve();
    await Promise.resolve();
    observer.stop();
    resolve();
    await start;
    expect(state).not.toHaveBeenCalledWith(source);
    expect(vi.getTimerCount()).toBe(0);
  });
  it("ended track revokes observation", async () => {
    await observer.start(source);
    track.dispatchEvent(new Event("ended"));
    expect(state).toHaveBeenLastCalledWith(null);
    expect(vi.getTimerCount()).toBe(0);
  });
});
