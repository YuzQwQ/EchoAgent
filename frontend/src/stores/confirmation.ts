import { defineStore } from "pinia";
import { computed, ref } from "vue";
import type { ToolConfirmationRequest } from "../types/messages";

export const useConfirmationStore = defineStore("confirmation", () => {
  const pending = ref<ToolConfirmationRequest | null>(null);
  const resolving = ref(false);
  const error = ref("");
  const visible = computed(() => pending.value !== null);

  function set(request: ToolConfirmationRequest): void {
    pending.value = request;
    resolving.value = false;
    error.value = "";
  }

  function beginResolve(): ToolConfirmationRequest | null {
    if (!pending.value || resolving.value) return null;
    resolving.value = true;
    error.value = "";
    return pending.value;
  }

  function fail(message: string): void {
    resolving.value = false;
    error.value = message;
  }

  function clear(): void {
    pending.value = null;
    resolving.value = false;
    error.value = "";
  }

  return { pending, resolving, error, visible, set, beginResolve, fail, clear };
});
