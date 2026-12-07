import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AgentClient } from "./agentClient";
import { ScreenObserver } from "./screenObserver";
import type { ObserverProtocolEvent } from "../types/messages";

const bridge = vi.hoisted(() => ({
  getScreenSourceId: vi.fn(async () => "screen:first"),
  selectCaptureSource: vi.fn(),
  revokeCaptureSource: vi.fn(async () => true),
}));
vi.mock("./electronBridge", () => ({ desktop: bridge }));

const source = {
  id: "window:chosen:0",
  instanceId: "local-instance",
  name: "Test Window",
  kind: "window" as const,
};
const sessionId = "a19912d4-793f-441f-ae81-8fd56ae3f200";
const streamingGrant = { ...source, observationSessionId: sessionId };
const revision = "fixture-revision";
const backend = "http://127.0.0.1:18000";
let track: EventTarget & { stop: ReturnType<typeof vi.fn> };
let media: ReturnType<typeof vi.fn>;
let observer: ScreenObserver;
let state: ReturnType<typeof vi.fn<(source: unknown) => void>>;
let play: ReturnType<typeof vi.spyOn>;
let deliver: (event: ObserverProtocolEvent) => void;
const requestObserverCapabilities = vi.fn<(requestId: string) => boolean>();
const startObserver = vi.fn<(sessionId: string, revision: string) => boolean>();
const stopObserver = vi.fn();
const sendObserverFrame = vi.fn();
const notice = vi.fn();
const invalidation = vi.fn();
const stream = () => ({ getTracks: () => [track] }) as unknown as MediaStream;

beforeEach(async () => {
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
  bridge.selectCaptureSource.mockResolvedValue(streamingGrant);
  state = vi.fn<(source: unknown) => void>();
  requestObserverCapabilities.mockReset().mockImplementation((requestId) => {
    deliver({
      type: "observer_capabilities",
      requestId,
      capabilities: {
        available: true,
        destination: "https://vision.example",
        revision,
      },
    });
    return true;
  });
  startObserver.mockReset().mockImplementation((id) => {
    deliver({ type: "observer_started", sessionId: id });
    return true;
  });
  observer = new ScreenObserver(
    {
      subscribeObserver(listener: (event: ObserverProtocolEvent) => void) {
        deliver = listener;
        return () => {};
      },
      requestObserverCapabilities,
      startObserver,
      stopObserver,
      sendObserverFrame,
      connectedServerOrigin: () => backend,
      isConnected: () => true,
    } as unknown as AgentClient,
    state,
    notice,
    invalidation,
  );
  await observer.getCapabilities();
});
afterEach(() => {
  observer.dispose();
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
    await observer.start(source, revision);
    expect(bridge.selectCaptureSource).toHaveBeenCalledWith(
      source.id,
      source.instanceId,
    );
    expect(media).toHaveBeenCalledWith(
      expect.objectContaining({ audio: false }),
    );
    expect(state).toHaveBeenLastCalledWith(streamingGrant);
    observer.stop();
    expect(startObserver).toHaveBeenCalledExactlyOnceWith(sessionId, revision);
    expect(stopObserver).toHaveBeenCalledExactlyOnceWith(sessionId);
    expect(track.stop).toHaveBeenCalled();
    expect(state).toHaveBeenLastCalledWith(null);
    expect(vi.getTimerCount()).toBe(0);
  });
  it("rejects stale consent and a grant without the trusted session ID", async () => {
    await expect(observer.start(source, "old-revision")).rejects.toThrow();
    expect(bridge.selectCaptureSource).not.toHaveBeenCalled();
    bridge.selectCaptureSource.mockResolvedValue(source);
    await expect(observer.start(source, revision)).rejects.toThrow();
    expect(media).not.toHaveBeenCalled();
    expect(startObserver).not.toHaveBeenCalled();
  });
  it("refuses blocked entries and mismatched window-instance grants", async () => {
    await expect(
      observer.start({ ...source, permission: "blocked" }, revision),
    ).rejects.toThrow();
    expect(bridge.selectCaptureSource).not.toHaveBeenCalled();
    bridge.selectCaptureSource.mockResolvedValue({
      ...streamingGrant,
      instanceId: "reopened",
    });
    await expect(observer.start(source, revision)).rejects.toThrow();
    expect(media).not.toHaveBeenCalled();
  });
  it("refuses an unavailable source without fallback", async () => {
    bridge.selectCaptureSource.mockResolvedValue(null);
    await expect(observer.start(source, revision)).rejects.toThrow();
    expect(media).not.toHaveBeenCalled();
  });
  it("stop during authorization cannot create a late stream", async () => {
    let resolve!: (value: typeof source) => void;
    bridge.selectCaptureSource.mockReturnValue(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const start = observer.start(source, revision);
    observer.stop();
    resolve(source);
    await start;
    expect(media).not.toHaveBeenCalled();
    expect(state).not.toHaveBeenCalledWith(
      expect.objectContaining({ id: source.id }),
    );
  });
  it("stop during acquisition stops late tracks", async () => {
    let resolve!: (value: MediaStream) => void;
    media.mockReturnValue(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const start = observer.start(source, revision);
    await Promise.resolve();
    observer.stop();
    resolve(stream());
    await start;
    expect(track.stop).toHaveBeenCalled();
    expect(state).not.toHaveBeenCalledWith(
      expect.objectContaining({ id: source.id }),
    );
    expect(vi.getTimerCount()).toBe(0);
  });
  it("playback failure releases all tracks", async () => {
    play.mockRejectedValue(new Error("play failed"));
    await expect(observer.start(source, revision)).rejects.toThrow(
      "play failed",
    );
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
    const start = observer.start(source, revision);
    await Promise.resolve();
    await Promise.resolve();
    observer.stop();
    resolve();
    await start;
    expect(state).not.toHaveBeenCalledWith(
      expect.objectContaining({ id: source.id }),
    );
    expect(vi.getTimerCount()).toBe(0);
  });
  it("ended track revokes observation", async () => {
    await observer.start(source, revision);
    track.dispatchEvent(new Event("ended"));
    expect(state).toHaveBeenLastCalledWith(null);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("captures only after the matching backend acknowledgment and drops late results", async () => {
    startObserver.mockReturnValueOnce(true);
    vi.spyOn(HTMLMediaElement.prototype, "readyState", "get").mockReturnValue(
      2,
    );
    vi.spyOn(HTMLVideoElement.prototype, "videoWidth", "get").mockReturnValue(
      640,
    );
    vi.spyOn(HTMLVideoElement.prototype, "videoHeight", "get").mockReturnValue(
      360,
    );
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage: vi.fn(),
      getImageData: () => ({ data: new Uint8ClampedArray(64) }),
    } as unknown as CanvasRenderingContext2D);
    const data = "data:image/jpeg;base64,AA==";
    vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue(data);
    sendObserverFrame.mockReturnValue(true);
    const start = observer.start(source, revision);
    await vi.advanceTimersByTimeAsync(500);
    expect(media).toHaveBeenCalled();
    expect(sendObserverFrame).not.toHaveBeenCalled();
    deliver({ type: "observer_started", sessionId: "wrong-session" });
    expect(state).toHaveBeenLastCalledWith(null);
    deliver({ type: "observer_started", sessionId });
    await start;
    await vi.advanceTimersByTimeAsync(150);
    expect(sendObserverFrame).toHaveBeenCalledExactlyOnceWith(sessionId, data);

    const result = {
      type: "observer_result" as const,
      content: "text",
      category: "NOTICE",
    };
    deliver({ ...result, sessionId });
    expect(notice).toHaveBeenLastCalledWith({
      type: "result",
      content: "text",
    });
    observer.stop();
    deliver({ ...result, sessionId, content: "late" });
    expect(notice).toHaveBeenLastCalledWith(null);
    expect(track.stop).toHaveBeenCalled();
  });

  it("revokes a pending start and drops its late acknowledgment", async () => {
    startObserver.mockReturnValueOnce(true);
    const started = observer.start(source, revision);
    await vi.advanceTimersByTimeAsync(0);
    observer.stop();
    deliver({ type: "observer_started", sessionId });
    await started;
    expect(stopObserver).toHaveBeenCalledExactlyOnceWith(sessionId);
    expect(state).toHaveBeenLastCalledWith(null);
    expect(track.stop).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("clears authorization when the connection changes during startup", async () => {
    startObserver.mockReturnValueOnce(true);
    const started = observer.start(source, revision);
    await vi.advanceTimersByTimeAsync(0);
    observer.invalidateConnection();
    deliver({ type: "observer_started", sessionId });
    await started;

    expect(invalidation).toHaveBeenCalledWith(
      "后端连接已变化，请重新确认接收方。",
    );
    expect(state).toHaveBeenLastCalledWith(null);
    expect(track.stop).toHaveBeenCalled();
    expect(sendObserverFrame).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
    await expect(observer.start(source, revision)).rejects.toThrow();
  });

  it("stops an idle session when the capability probe reports a new destination", async () => {
    await observer.start(source, revision);
    requestObserverCapabilities.mockImplementationOnce((requestId) => {
      deliver({
        type: "observer_capabilities",
        requestId,
        capabilities: {
          available: true,
          destination: "https://new-vision.example",
          revision: "new-revision",
        },
      });
      return true;
    });
    await vi.advanceTimersByTimeAsync(15_000);
    expect(stopObserver).toHaveBeenCalledExactlyOnceWith(sessionId);
    expect(invalidation).toHaveBeenCalledOnce();
    expect(notice).toHaveBeenLastCalledWith(
      expect.objectContaining({ type: "error" }),
    );
    await expect(observer.start(source, revision)).rejects.toThrow();
    expect(track.stop).toHaveBeenCalled();
  });

  it("times out a legacy backend without requesting media", async () => {
    observer.invalidateConnection();
    requestObserverCapabilities.mockReturnValueOnce(true);
    const capability = expect(observer.getCapabilities()).rejects.toThrow(
      "新版观察协议",
    );
    await vi.advanceTimersByTimeAsync(4000);
    await capability;
    expect(media).not.toHaveBeenCalled();
  });
});
