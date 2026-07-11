import { defineStore } from "pinia";
import { computed, ref } from "vue";
import type { TraceEvent } from "../types/messages";

const MAX_EVENTS = 1000;
const SECRET_KEY = /(token|api[_-]?key|authorization)/i;

function sanitize(value: unknown, key = ""): unknown {
  if (SECRET_KEY.test(key)) return "[REDACTED]";
  if (typeof value === "string") {
    if (
      /^data:(image|audio)\//i.test(value) ||
      (value.length > 5000 && /^[A-Za-z0-9+/=]+$/.test(value))
    ) {
      return `[binary content: ${value.length} chars]`;
    }
    return value.length > 500 ? `${value.slice(0, 500)}…` : value;
  }
  if (Array.isArray(value))
    return value.slice(0, 50).map((item) => sanitize(item));
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value).map(([childKey, child]) => [
        childKey,
        sanitize(child, childKey),
      ]),
    );
  }
  return value;
}

export const useTraceStore = defineStore("trace", () => {
  const events = ref<TraceEvent[]>([]);
  const showDebug = ref(false);
  const detached = ref(false);
  const visibleEvents = computed(() =>
    showDebug.value
      ? events.value
      : events.value.filter((event) => event.level !== "debug"),
  );

  function add(event: TraceEvent): void {
    events.value.push(sanitize(event) as TraceEvent);
    if (events.value.length > MAX_EVENTS)
      events.value.splice(0, events.value.length - MAX_EVENTS);
  }
  function clear(): void {
    events.value = [];
  }
  function copyText(): string {
    return visibleEvents.value
      .map((event) => {
        const time = event.timestamp
          ? new Date(event.timestamp).toLocaleTimeString("zh-CN", {
              hour12: false,
            })
          : "--:--:--";
        const details = [event.tool, event.action, event.path, event.error_type]
          .filter(Boolean)
          .join(" · ");
        return `[${time}] [${event.level || "info"}] ${event.event} ${event.message || ""}${details ? ` · ${details}` : ""}`;
      })
      .join("\n");
  }
  return { events, visibleEvents, showDebug, detached, add, clear, copyText };
});
