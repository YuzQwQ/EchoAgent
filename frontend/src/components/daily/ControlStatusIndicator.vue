<script setup lang="ts">
import { computed } from "vue";
import { Octagon, Pause, Play } from "lucide-vue-next";
import { useControlStore } from "../../stores/control";

const control = useControlStore();
const label = computed(() => {
  if (control.session?.state === "running") return "控制中";
  if (control.session?.state === "paused") return "控制已暂停";
  return "正在停止";
});
</script>

<template>
  <Transition name="control-status">
    <aside
      v-if="control.active && control.session"
      class="daily-control-indicator no-drag"
      aria-live="polite"
    >
      <span class="daily-control-state" :class="control.session.state">
        <Pause v-if="control.session.state === 'paused'" :size="14" />
        <Play v-else :size="14" />
      </span>
      <div>
        <small>{{ label }}</small>
        <strong>{{ control.session.target }}</strong>
      </div>
      <button
        type="button"
        title="紧急停止连续控制"
        aria-label="紧急停止连续控制并撤销授权"
        :disabled="!control.connected"
        @click="control.emergencyStop"
      >
        <Octagon :size="16" />
      </button>
    </aside>
  </Transition>
</template>
