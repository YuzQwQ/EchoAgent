import { defineStore } from "pinia";
import { computed, ref } from "vue";
import type { TraceEvent } from "../types/messages";
import { sanitizeTraceEvent } from "../services/traceSanitizer";
import { useSettingsStore } from "./settings";

const MAX_EVENTS = 1000;

export const useTraceStore = defineStore("trace", () => {
  const settings = useSettingsStore();
  const knownSecrets = new Set<string>();
  const events = ref<TraceEvent[]>([]);
  const showDebug = ref(false);
  const detached = ref(false);
  const visibleEvents = computed(() =>
    showDebug.value
      ? events.value
      : events.value.filter((event) => event.level !== "debug"),
  );

  function add(event: TraceEvent): void {
    for (const value of [
      settings.values.accessToken,
      settings.values.adminToken,
    ]) {
      if (value.trim()) {
        knownSecrets.add(value);
        knownSecrets.add(value.trim());
      }
    }
    while (knownSecrets.size > 32)
      knownSecrets.delete(knownSecrets.values().next().value!);
    events.value.push(sanitizeTraceEvent(event, [...knownSecrets]));
    if (events.value.length > MAX_EVENTS)
      events.value.splice(0, events.value.length - MAX_EVENTS);
  }
  function clear(): void {
    events.value = [];
  }
  function windowPayload(): { events: TraceEvent[] } {
    // Sanitized data is JSON-safe; IPC cannot clone Vue's reactive proxies.
    const recent: TraceEvent[] = [];
    let bytes = 32;
    const encoder = new TextEncoder();
    for (let index = events.value.length - 1; index >= 0; index -= 1) {
      const json = JSON.stringify(events.value[index]);
      bytes += encoder.encode(json).length + 1;
      if (bytes > 512 * 1024) break;
      recent.push(JSON.parse(json) as TraceEvent);
    }
    return { events: recent.reverse() };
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
  return {
    events,
    visibleEvents,
    showDebug,
    detached,
    add,
    clear,
    copyText,
    windowPayload,
  };
});
