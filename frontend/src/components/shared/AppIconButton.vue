<script setup lang="ts">
import type { Component } from "vue";

defineProps<{
  label: string;
  icon: Component;
  active?: boolean;
  danger?: boolean;
  disabled?: boolean;
}>();

defineEmits<{
  click: [event: MouseEvent];
  pointerdown: [event: PointerEvent];
  pointerup: [event: PointerEvent];
  pointerleave: [event: PointerEvent];
}>();
</script>

<template>
  <button
    class="icon-button no-drag"
    :class="{ active, danger }"
    type="button"
    :title="label"
    :aria-label="label"
    :aria-pressed="active"
    :disabled="disabled"
    @click="$emit('click', $event)"
    @pointerdown="$emit('pointerdown', $event)"
    @pointerup="$emit('pointerup', $event)"
    @pointerleave="$emit('pointerleave', $event)"
  >
    <component :is="icon" :size="18" :stroke-width="1.8" />
  </button>
</template>
