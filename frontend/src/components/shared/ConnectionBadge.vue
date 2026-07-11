<script setup lang="ts">
import { computed } from "vue";
import { useRuntimeStore } from "../../stores/runtime";

const runtime = useRuntimeStore();
const state = computed(() =>
  runtime.connected ? "online" : runtime.connecting ? "connecting" : "offline",
);
</script>

<template>
  <div class="connection-badge" :class="state" role="status">
    <span class="connection-dot" />
    <span>{{ runtime.connectionLabel }}</span>
  </div>
</template>
