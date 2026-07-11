import { computed, createApp, defineComponent, h, ref } from "vue";
import { Clipboard, Trash2 } from "lucide-vue-next";
import type { TraceEvent } from "./types/messages";
import "./styles/tokens.css";
import "./styles/global.css";

const TraceWindowApp = defineComponent({
  setup() {
    const events = ref<TraceEvent[]>([]);
    const showDebug = ref(false);
    const visible = computed(() =>
      showDebug.value
        ? events.value
        : events.value.filter((event) => event.level !== "debug"),
    );
    const unsubscribe = window.echoDesktop.onTraceEvents((payload) => {
      events.value = (payload.events || []) as TraceEvent[];
    });
    window.addEventListener("beforeunload", unsubscribe, { once: true });
    window.echoDesktop.traceWindowReady();
    const copy = async () =>
      navigator.clipboard.writeText(
        visible.value
          .map(
            (event) =>
              `[${event.timestamp || ""}] [${event.level || "info"}] ${event.event} ${event.message || ""}`,
          )
          .join("\n"),
      );
    return () =>
      h("main", { class: "detached-trace" }, [
        h("header", { class: "detached-trace-header" }, [
          h("div", [
            h("strong", "Echo 运行日志"),
            h("span", `${visible.value.length} 条`),
          ]),
          h("div", { class: "toolbar-actions" }, [
            h("label", { class: "debug-toggle" }, [
              h("input", {
                type: "checkbox",
                checked: showDebug.value,
                onChange: (event: Event) => {
                  showDebug.value = (event.target as HTMLInputElement).checked;
                },
              }),
              "Debug",
            ]),
            h("button", { title: "复制日志", onClick: copy }, [
              h(Clipboard, { size: 16 }),
            ]),
            h(
              "button",
              {
                title: "清空日志",
                onClick: () => window.echoDesktop.requestTraceClear(),
              },
              [h(Trash2, { size: 16 })],
            ),
          ]),
        ]),
        h(
          "div",
          { class: "trace-table" },
          visible.value.map((event: TraceEvent, index: number) =>
            h(
              "div",
              {
                class: ["trace-entry", event.level || "info"],
                key: `${event.trace_id}-${event.event}-${index}`,
              },
              [
                h(
                  "time",
                  event.timestamp
                    ? new Date(event.timestamp).toLocaleTimeString("zh-CN", {
                        hour12: false,
                      })
                    : "--:--:--",
                ),
                h("span", { class: "trace-level" }, event.level || "info"),
                h("strong", event.event),
                h("p", event.message || ""),
                event.tool || event.path
                  ? h(
                      "code",
                      [event.tool, event.action, event.path]
                        .filter(Boolean)
                        .join(" · "),
                    )
                  : null,
              ],
            ),
          ),
        ),
      ]);
  },
});

createApp(TraceWindowApp).mount("#trace-app");
