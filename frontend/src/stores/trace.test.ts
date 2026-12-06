import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useTraceStore } from "./trace";
import { useSettingsStore } from "./settings";

describe("TraceStore", () => {
  beforeEach(() => {
    localStorage.clear();
    setActivePinia(createPinia());
  });

  it("redacts secrets and bounds long previews", () => {
    const store = useTraceStore();
    store.add({
      type: "trace_event",
      event: "request",
      level: "debug",
      token: "secret",
      content_preview: "x".repeat(800),
    });
    expect(store.events[0].token).toBe("[REDACTED]");
    expect(String(store.events[0].content_preview).length).toBeLessThan(510);
  });

  it("filters debug events without deleting them", () => {
    const store = useTraceStore();
    store.add({ type: "trace_event", event: "debug", level: "debug" });
    store.add({ type: "trace_event", event: "chat_start", level: "info" });
    expect(store.visibleEvents).toHaveLength(1);
    store.showDebug = true;
    expect(store.visibleEvents).toHaveLength(2);
  });

  it("exports a plain, independently mutable, redacted IPC snapshot", () => {
    const store = useTraceStore();
    store.add({
      type: "trace_event",
      event: "snapshot",
      message: "Bearer ipc-secret-value",
      nested: { api_key: "nested-secret" },
    });
    const payload = store.windowPayload();
    expect(() => structuredClone(payload)).not.toThrow();
    expect(JSON.stringify(payload)).not.toContain("ipc-secret-value");
    expect(JSON.stringify(payload)).not.toContain("nested-secret");
    payload.events[0].message = "snapshot changed";
    expect(store.events[0].message).not.toBe("snapshot changed");
  });

  it("redacts known client credentials before truncation and before any copy/forwarding", () => {
    const settings = useSettingsStore();
    settings.values.accessToken = "private/access+credential";
    settings.values.adminToken = "private-admin-credential";
    const store = useTraceStore();
    store.add({
      type: "trace_event",
      event: "request",
      level: "info",
      message: "x".repeat(490) + settings.values.accessToken,
      content_preview: `detail ${encodeURIComponent(settings.values.accessToken)} ${settings.values.adminToken}`,
    });
    const serialized = JSON.stringify(store.events);
    expect(serialized).not.toContain("private");
    expect(serialized).not.toContain(
      encodeURIComponent(settings.values.accessToken),
    );
    expect(store.copyText()).not.toContain("private");
    expect(String(store.events[0].message)).toContain("[REDACTED]");
  });

  it("redacts authorization, URL parameters and recognizable key formats in free text", () => {
    const store = useTraceStore();
    store.add({
      type: "trace_event",
      event: "request",
      message:
        'Bearer raw-bearer-value; url=wss://example/ws?access_token=query-value&ticket=short-ticket; api_key="plain-key-value"; sk-example-key-123456; fc-example-key-123456',
    });
    const serialized = JSON.stringify(store.events);
    for (const value of [
      "raw-bearer-value",
      "query-value",
      "short-ticket",
      "plain-key-value",
      "sk-example-key-123456",
      "fc-example-key-123456",
    ])
      expect(serialized).not.toContain(value);
    expect(store.copyText()).toContain("[REDACTED]");
  });

  it("matches the trimmed credentials used by the connection client", () => {
    useSettingsStore().values.accessToken = "  trimmed-client-credential  ";
    const store = useTraceStore();
    store.add({
      type: "trace_event",
      event: "request",
      message: "upstream echoed trimmed-client-credential",
    });
    expect(JSON.stringify(store.events)).not.toContain(
      "trimmed-client-credential",
    );
  });

  it("redacts URL-encoded credentials with lowercase percent escapes", () => {
    useSettingsStore().values.accessToken = "client/encoded+credential";
    const encoded = encodeURIComponent("client/encoded+credential").replace(
      /%[0-9A-F]{2}/g,
      (part) => part.toLowerCase(),
    );
    const store = useTraceStore();
    store.add({
      type: "trace_event",
      event: "request",
      message: `encoded credential ${encoded}`,
    });
    expect(JSON.stringify(store.events)).not.toContain(encoded);
  });

  it("redacts nested password and secret fields and binary payloads", () => {
    const store = useTraceStore();
    store.add({
      type: "trace_event",
      event: "request",
      details: {
        password: "password-value",
        client_secret: "secret-value",
        authorization: "auth-value",
        audio: "data:audio/wav;base64,AAAA",
      },
    });
    const serialized = JSON.stringify(store.events);
    expect(serialized).not.toContain("password-value");
    expect(serialized).not.toContain("secret-value");
    expect(serialized).not.toContain("auth-value");
    expect(serialized).toContain("binary content");
  });

  it("handles cyclic objects and bounds deep, broad, and long diagnostic payloads", () => {
    const store = useTraceStore();
    const cycle: Record<string, unknown> = {};
    cycle.self = cycle;
    expect(() =>
      store.add({ type: "trace_event", event: "cyclic", details: cycle }),
    ).not.toThrow();
    let nested: unknown = "deep";
    for (let i = 0; i < 30; i++) nested = { child: nested };
    store.add({
      type: "trace_event",
      event: "large",
      details: nested,
      many: Array.from({ length: 10000 }, () => "x".repeat(10000)),
    });
    expect(JSON.stringify(store.events).length).toBeLessThan(15000);
  });

  it("keeps ordinary diagnostics readable and event retention bounded", () => {
    const store = useTraceStore();
    store.add({
      type: "trace_event",
      event: "connection",
      message: "连接成功，共 12 条记录",
      elapsed_ms: 12,
    });
    expect(store.copyText()).toContain("连接成功，共 12 条记录");
    for (let i = 0; i < 1010; i++)
      store.add({ type: "trace_event", event: `event_${i}` });
    expect(store.events).toHaveLength(1000);
  });

  it("keeps the newest detached snapshot within the IPC byte budget", () => {
    const store = useTraceStore();
    for (let i = 0; i < 1000; i++)
      store.add({
        type: "trace_event",
        event: `event_${i}`,
        message: "界".repeat(500),
      });
    const payload = store.windowPayload();
    expect(
      new TextEncoder().encode(JSON.stringify(payload)).length,
    ).toBeLessThanOrEqual(512 * 1024);
    expect(payload.events.length).toBeLessThan(1000);
    expect(payload.events.at(-1)?.event).toBe("event_999");
    expect(store.events).toHaveLength(1000);
  });
});
