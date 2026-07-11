<script setup lang="ts">
import { nextTick, watch } from "vue";
import { Clipboard, ExternalLink, Terminal, Trash2 } from "lucide-vue-next";
import { desktop } from "../../services/electronBridge";
import { useTraceStore } from "../../stores/trace";

const trace = useTraceStore();
async function copy(): Promise<void> {
  await navigator.clipboard.writeText(trace.copyText());
}
async function detach(): Promise<void> {
  if (await desktop.openTraceWindow()) {
    trace.detached = true;
    desktop.updateTraceWindow({ events: trace.events });
  }
}
watch(
  () => trace.events.length,
  () => {
    if (trace.detached) desktop.updateTraceWindow({ events: trace.events });
    void nextTick();
  },
);
</script>

<template>
  <section class="trace-view">
    <header class="view-toolbar">
      <div>
        <Terminal :size="18" /><strong>运行日志</strong
        ><span>{{ trace.visibleEvents.length }} 条</span>
      </div>
      <div class="toolbar-actions">
        <label class="debug-toggle"
          ><input v-model="trace.showDebug" type="checkbox" />Debug</label
        >
        <button title="复制日志" @click="copy"><Clipboard :size="16" /></button>
        <button title="分离日志窗口" @click="detach">
          <ExternalLink :size="16" />
        </button>
        <button title="清空日志" @click="trace.clear">
          <Trash2 :size="16" />
        </button>
      </div>
    </header>
    <div class="trace-table">
      <div v-if="!trace.visibleEvents.length" class="conversation-empty">
        <Terminal :size="28" /><strong>等待运行事件</strong>
        <p>模型请求、工具调用和错误会显示在这里。</p>
      </div>
      <div
        v-for="(event, index) in trace.visibleEvents"
        :key="`${event.trace_id}-${event.event}-${index}`"
        class="trace-entry"
        :class="event.level || 'info'"
      >
        <time>{{
          event.timestamp
            ? new Date(event.timestamp).toLocaleTimeString("zh-CN", {
                hour12: false,
              })
            : "--:--:--"
        }}</time>
        <span class="trace-level">{{ event.level || "info" }}</span>
        <strong>{{ event.event }}</strong>
        <p>{{ event.message }}</p>
        <code v-if="event.tool || event.path">{{
          [event.tool, event.action, event.path].filter(Boolean).join(" · ")
        }}</code>
      </div>
    </div>
  </section>
</template>
