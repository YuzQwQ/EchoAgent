import { defineStore } from "pinia";
import { ref } from "vue";
import {
  cancelTask as requestCancellation,
  createTask as requestCreation,
  fetchTasks,
  resolveTaskConfirmation as requestConfirmation,
} from "../services/tasks";
import type { OneShotTask, TaskCreatePayload } from "../types/tasks";
import { useSettingsStore } from "./settings";

const POLL_INTERVAL_MS = 1500;

export const useTaskStore = defineStore("tasks", () => {
  const items = ref<OneShotTask[]>([]);
  const enabled = ref(true);
  const loading = ref(false);
  const creating = ref(false);
  const mutatingIds = ref<string[]>([]);
  const error = ref("");
  let pollTimer: ReturnType<typeof setInterval> | null = null;
  let reloadPromise: Promise<void> | null = null;

  function upsert(task: OneShotTask): void {
    const index = items.value.findIndex((item) => item.id === task.id);
    if (index >= 0) items.value[index] = task;
    else items.value.unshift(task);
    items.value.sort((left, right) =>
      right.updated_at.localeCompare(left.updated_at),
    );
  }

  function setMutating(taskId: string, value: boolean): void {
    if (value) {
      if (!mutatingIds.value.includes(taskId)) mutatingIds.value.push(taskId);
      return;
    }
    mutatingIds.value = mutatingIds.value.filter((id) => id !== taskId);
  }

  async function reload(silent = false): Promise<void> {
    if (reloadPromise) return reloadPromise;
    const operation = (async () => {
      const settings = useSettingsStore();
      if (!silent) loading.value = true;
      try {
        const response = await fetchTasks(
          settings.values.serverAddress,
          settings.values.accessToken,
          settings.values.adminToken,
        );
        items.value = response.tasks;
        enabled.value = response.enabled;
        error.value = "";
      } catch (cause) {
        error.value = cause instanceof Error ? cause.message : String(cause);
      } finally {
        if (!silent) loading.value = false;
      }
    })();
    reloadPromise = operation;
    try {
      await operation;
    } finally {
      if (reloadPromise === operation) reloadPromise = null;
    }
  }

  async function create(payload: TaskCreatePayload): Promise<boolean> {
    if (creating.value) return false;
    const settings = useSettingsStore();
    creating.value = true;
    error.value = "";
    try {
      const response = await requestCreation(
        settings.values.serverAddress,
        payload,
        settings.values.adminToken,
      );
      upsert(response.task);
      return true;
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : String(cause);
      return false;
    } finally {
      creating.value = false;
    }
  }

  async function cancel(taskId: string): Promise<boolean> {
    if (mutatingIds.value.includes(taskId)) return false;
    const settings = useSettingsStore();
    setMutating(taskId, true);
    error.value = "";
    try {
      const response = await requestCancellation(
        settings.values.serverAddress,
        taskId,
        settings.values.adminToken,
      );
      upsert(response.task);
      return true;
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : String(cause);
      return false;
    } finally {
      setMutating(taskId, false);
    }
  }

  async function resolveConfirmation(
    task: OneShotTask,
    approved: boolean,
  ): Promise<boolean> {
    if (
      mutatingIds.value.includes(task.id) ||
      !task.confirmation?.confirmation_id
    ) {
      return false;
    }
    const settings = useSettingsStore();
    setMutating(task.id, true);
    error.value = "";
    try {
      const response = await requestConfirmation(
        settings.values.serverAddress,
        task.id,
        task.confirmation.confirmation_id,
        approved,
        settings.values.adminToken,
      );
      upsert(response.task);
      return true;
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : String(cause);
      return false;
    } finally {
      setMutating(task.id, false);
    }
  }

  function startPolling(): void {
    if (pollTimer !== null) return;
    void reload();
    pollTimer = setInterval(() => void reload(true), POLL_INTERVAL_MS);
  }

  function stopPolling(): void {
    if (pollTimer === null) return;
    clearInterval(pollTimer);
    pollTimer = null;
  }

  return {
    items,
    enabled,
    loading,
    creating,
    mutatingIds,
    error,
    reload,
    create,
    cancel,
    resolveConfirmation,
    startPolling,
    stopPolling,
  };
});
