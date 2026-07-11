import { defineStore } from "pinia";
import { reactive, ref } from "vue";
import { desktop } from "../services/electronBridge";
import {
  fetchRuntimeConfig,
  updateRuntimeConfig,
} from "../services/runtimeConfig";
import { loadSettings, persistSettings } from "../services/storage";

export const useSettingsStore = defineStore("settings", () => {
  const values = reactive(loadSettings());
  const loading = ref(false);
  const error = ref("");

  async function loadWorkspace(): Promise<void> {
    try {
      const config = await fetchRuntimeConfig(
        values.serverAddress,
        values.accessToken,
        values.adminToken,
      );
      values.workspaceRoot =
        config?.workspace?.root || config?.workspace_root || "";
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : String(cause);
    }
  }

  async function chooseWorkspace(): Promise<void> {
    const selected = await desktop.selectWorkspaceDirectory();
    if (selected) values.workspaceRoot = selected;
  }

  async function save(): Promise<void> {
    loading.value = true;
    error.value = "";
    try {
      persistSettings(values);
      if (values.workspaceRoot) {
        await updateRuntimeConfig(
          values.serverAddress,
          { workspace_root: values.workspaceRoot },
          values.accessToken,
          values.adminToken,
        );
      }
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : String(cause);
      throw cause;
    } finally {
      loading.value = false;
    }
  }

  return { values, loading, error, loadWorkspace, chooseWorkspace, save };
});
