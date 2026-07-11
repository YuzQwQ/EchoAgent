import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useTraceStore } from "./trace";

describe("TraceStore", () => {
  beforeEach(() => setActivePinia(createPinia()));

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
});
