<script setup lang="ts">
defineProps<{ message: string }>();
</script>

<template>
  <div class="toast-notice" role="status">{{ message }}</div>
</template>
