import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AgentClient, type AgentClientOptions } from "./agentClient";

class SocketStub {
  static OPEN = 1;
  static instances: SocketStub[] = [];
  readyState = 0;
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public url: string) {
    SocketStub.instances.push(this);
  }
  close() {
    this.readyState = 3;
    this.onclose?.();
  }
  send(data: string) {
    void data;
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

function response(ticket: unknown, status = 200): Response {
  return {
    ok: status === 200,
    status,
    json: async () => ({ ticket }),
  } as Response;
}

describe("AgentClient credential-safe connections", () => {
  let client: AgentClient;
  let fetchMock: ReturnType<typeof vi.fn>;
  let options: AgentClientOptions;
  let events: unknown[];
  beforeEach(() => {
    vi.useFakeTimers();
    SocketStub.instances = [];
    vi.stubGlobal("WebSocket", SocketStub);
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    options = {
      getServerAddress: () => "127.0.0.1:18000",
      getAccessToken: () => "long-lived-access-token",
      getAdminToken: () => "long-lived-admin-token",
    };
    client = new AgentClient(options);
    events = [];
    client.subscribe((event) => events.push(event));
  });
  afterEach(() => {
    client.disconnect();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("keeps TTS warnings separate from assistant failure and preserves partial error metadata", async () => {
    fetchMock.mockResolvedValue(response("ticket_123"));
    await client.connect();
    const socket = SocketStub.instances[0];
    socket.readyState = 1;
    socket.onopen?.();
    const receive = (data: unknown) =>
      socket.onmessage?.({ data: JSON.stringify(data) });
    receive({ type: "chunk", content: "partial answer" });
    receive({
      type: "warning",
      service: "tts",
      error_type: "timeout",
      content: "语音不可用",
    });
    expect(events).toContainEqual(
      expect.objectContaining({ type: "service_warning", service: "tts" }),
    );
    expect(events).not.toContainEqual(
      expect.objectContaining({ type: "assistant_done" }),
    );
    receive({
      type: "error",
      service: "llm",
      error_type: "timeout",
      partial: true,
      retryable: false,
      content: "生成中断",
    });
    expect(events).toContainEqual(
      expect.objectContaining({
        type: "error",
        partial: true,
        retryable: false,
        errorType: "timeout",
      }),
    );
    expect(events).toContainEqual(
      expect.objectContaining({
        type: "assistant_chunk",
        content: "partial answer",
      }),
    );
  });

  it("sends only scoped v1 observation messages", async () => {
    fetchMock.mockResolvedValue(response("ticket_123"));
    await client.connect();
    const socket = SocketStub.instances[0];
    socket.readyState = 1;
    socket.onopen?.();
    const send = vi.spyOn(socket, "send");
    const id = "92286c99-3cbe-42cc-88b9-86e1924c1882";
    client.requestObserverCapabilities(id);
    client.startObserver(id, "fixture-revision");
    client.sendObserverFrame(id, "data:image/jpeg;base64,fixture");
    client.stopObserver(id);
    expect(client.connectedServerOrigin()).toBe("http://127.0.0.1:18000");
    expect(send.mock.calls.map(([data]) => JSON.parse(data))).toEqual([
      { type: "observer_capabilities", version: 1, request_id: id },
      {
        type: "observer_start",
        version: 1,
        session_id: id,
        revision: "fixture-revision",
      },
      {
        type: "observer_frame",
        version: 1,
        session_id: id,
        content: "data:image/jpeg;base64,fixture",
      },
      { type: "observer_stop", version: 1, session_id: id },
    ]);
  });

  it("keeps observer events off the chat/Trace bus and rejects unsafe capability addresses", async () => {
    fetchMock.mockResolvedValue(response("ticket_123"));
    await client.connect();
    const socket = SocketStub.instances[0];
    socket.readyState = 1;
    socket.onopen?.();
    const observer = vi.fn();
    client.subscribeObserver(observer);
    const id = "92286c99-3cbe-42cc-88b9-86e1924c1882";
    const receive = (data: unknown) =>
      socket.onmessage?.({ data: JSON.stringify(data) });
    const capability = {
      type: "observer_capabilities",
      version: 1,
      request_id: id,
      available: true,
      revision: "revision",
      destination: "https://vision.example",
    };
    receive({
      ...capability,
      destination: "https://vision.example?token=private",
    });
    receive({ ...capability, version: 2 });
    receive(capability);
    receive({
      type: "observer_result",
      version: 1,
      session_id: id,
      content: "local-only",
      category: "NOTICE",
    });
    receive({
      type: "observer_error",
      version: 1,
      session_id: id,
      error_type: "configuration_changed",
      content: "provider detail",
    });
    expect(observer.mock.calls).toEqual([
      [
        {
          type: "observer_capabilities",
          requestId: id,
          capabilities: {
            available: true,
            destination: "https://vision.example",
            revision: "revision",
          },
        },
      ],
      [
        {
          type: "observer_result",
          sessionId: id,
          content: "local-only",
          category: "NOTICE",
        },
      ],
      [
        {
          type: "observer_error",
          sessionId: id,
          errorType: "configuration_changed",
        },
      ],
    ]);
    expect(events).toEqual([{ type: "connected" }]);
  });

  it("sends credentials only in ticket headers and opens a ticket-only WebSocket", async () => {
    fetchMock.mockResolvedValue(response("ticket_123"));
    await client.connect();
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://127.0.0.1:18000/auth/ws-ticket",
    );
    expect(fetchMock.mock.calls[0][1].headers).toEqual({
      "X-Access-Token": options.getAccessToken(),
      "X-Admin-Token": options.getAdminToken(),
    });
    const url = new URL(SocketStub.instances[0].url);
    expect([...url.searchParams.entries()]).toEqual([["ticket", "ticket_123"]]);
    expect(url.toString()).not.toContain(options.getAccessToken());
    SocketStub.instances[0].readyState = 1;
    SocketStub.instances[0].onopen?.();
    expect(events).toContainEqual({ type: "connected" });
  });

  it("does not create a socket when ticket authorization fails and retries safely", async () => {
    fetchMock.mockResolvedValue(response(null, 403));
    await client.connect();
    expect(SocketStub.instances).toHaveLength(0);
    expect(events).toContainEqual({ type: "disconnected" });
    expect(events).toContainEqual(
      expect.objectContaining({
        type: "diagnostic",
        message: expect.stringContaining("403"),
      }),
    );
    await vi.advanceTimersByTimeAsync(2999);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fetchMock.mockResolvedValue(response("recovered_ticket"));
    await vi.advanceTimersByTimeAsync(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(SocketStub.instances).toHaveLength(1);
    expect(
      new URL(SocketStub.instances[0].url).searchParams.get("ticket"),
    ).toBe("recovered_ticket");
  });

  it("does not echo provider error details or fall back to credential URLs on network failure", async () => {
    fetchMock.mockRejectedValue(
      new Error(`Authorization: Bearer ${options.getAdminToken()}`),
    );
    await client.connect();
    expect(SocketStub.instances).toHaveLength(0);
    expect(JSON.stringify(events)).not.toContain(options.getAdminToken());
    expect(events).toContainEqual(
      expect.objectContaining({ type: "diagnostic" }),
    );
  });

  it.each([
    null,
    undefined,
    "",
    "   ",
    {},
    123,
    "invalid ticket",
    "x".repeat(3000),
    "long-lived-access-token",
  ])("rejects invalid ticket payload %#", async (ticket) => {
    fetchMock.mockResolvedValue(response(ticket));
    await client.connect();
    expect(SocketStub.instances).toHaveLength(0);
    expect(events).toContainEqual({ type: "disconnected" });
  });

  it("handles invalid JSON without exposing a response body", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => {
        throw new Error(options.getAccessToken());
      },
    });
    await client.connect();
    expect(SocketStub.instances).toHaveLength(0);
    expect(JSON.stringify(events)).not.toContain(options.getAccessToken());
  });

  it("keeps the existing credential-free local connection", async () => {
    options.getAccessToken = () => "";
    options.getAdminToken = () => "";
    await client.connect();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(SocketStub.instances).toHaveLength(1);
    expect(new URL(SocketStub.instances[0].url).search).toBe("");
  });

  it("uses the admin header when only an admin token is configured", async () => {
    options.getAccessToken = () => "";
    fetchMock.mockResolvedValue(response("admin_ticket"));
    await client.connect();
    expect(fetchMock.mock.calls[0][1].headers).toEqual({
      "X-Admin-Token": options.getAdminToken(),
    });
    expect(
      new URL(SocketStub.instances[0].url).searchParams.get("ticket"),
    ).toBe("admin_ticket");
  });

  it("ignores a late successful ticket after disconnect and aborts the request", async () => {
    const waiting = deferred<Response>();
    fetchMock.mockReturnValue(waiting.promise);
    const connecting = client.connect();
    client.disconnect();
    expect(fetchMock.mock.calls[0][1].signal.aborted).toBe(true);
    waiting.resolve(response("late_ticket"));
    await connecting;
    expect(SocketStub.instances).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(30000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("supersedes an older ticket request without creating a stale socket", async () => {
    const first = deferred<Response>();
    fetchMock
      .mockReturnValueOnce(first.promise)
      .mockResolvedValueOnce(response("new_ticket"));
    const oldConnect = client.connect();
    await client.connect();
    first.resolve(response("old_ticket"));
    await oldConnect;
    expect(SocketStub.instances).toHaveLength(1);
    expect(
      new URL(SocketStub.instances[0].url).searchParams.get("ticket"),
    ).toBe("new_ticket");
  });

  it("times out ticket retrieval and schedules a single retry", async () => {
    fetchMock.mockImplementation(
      (_url, init) =>
        new Promise((_resolve, reject) => {
          init.signal.addEventListener("abort", () =>
            reject(new DOMException("Aborted", "AbortError")),
          );
        }),
    );
    const connecting = client.connect();
    await vi.advanceTimersByTimeAsync(10000);
    await connecting;
    expect(SocketStub.instances).toHaveLength(0);
    expect(events).toContainEqual(
      expect.objectContaining({ type: "diagnostic" }),
    );
    expect(vi.getTimerCount()).toBe(1);
  });

  it("cancels scheduled retries on manual disconnect", async () => {
    fetchMock.mockResolvedValue(response(null, 503));
    await client.connect();
    client.disconnect();
    await vi.advanceTimersByTimeAsync(30000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(SocketStub.instances).toHaveLength(0);
  });

  it("ignores callbacks from sockets replaced by a newer connect", async () => {
    fetchMock.mockResolvedValue(response("test_ticket"));
    await client.connect();
    const oldSocket = SocketStub.instances[0];
    await client.connect();
    events.length = 0;
    oldSocket.onopen?.();
    oldSocket.onmessage?.({
      data: JSON.stringify({ type: "chunk", content: "stale" }),
    });
    oldSocket.onclose?.();
    expect(events).toEqual([]);
    expect(vi.getTimerCount()).toBe(0);
  });
});
