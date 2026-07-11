<script setup lang="ts">
import { computed } from "vue";
import { CheckCircle2, CircleDashed, Wrench, XCircle } from "lucide-vue-next";
import { useTraceStore } from "../../stores/trace";

const trace = useTraceStore();
const tools = computed(() =>
  trace.events
    .filter(
      (event) => event.event === "tool_call" || event.event === "tool_result",
    )
    .slice(-8)
    .reverse(),
);
</script>

<template>
  <div class="tool-activity">
    <div v-if="!tools.length" class="empty-copy">本轮还没有工具活动</div>
    <article
      v-for="(event, index) in tools"
      :key="`${event.trace_id}-${event.event}-${index}`"
      class="tool-card"
      :class="
        event.ok === false
          ? 'failed'
          : event.event === 'tool_result'
            ? 'complete'
            : 'running'
      "
    >
      <div class="tool-state-icon">
        <XCircle v-if="event.ok === false" :size="17" />
        <CheckCircle2 v-else-if="event.event === 'tool_result'" :size="17" />
        <CircleDashed v-else :size="17" />
      </div>
      <div>
        <strong><Wrench :size="14" /> {{ event.tool || "工具" }}</strong>
        <p>{{ event.message || event.action || "正在执行" }}</p>
        <code v-if="event.path">{{ event.path }}</code>
      </div>
    </article>
  </div>
</template>
