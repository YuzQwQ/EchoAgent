import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { desktop, type ShellMode } from "../services/electronBridge";

export const useRuntimeStore = defineStore("runtime", () => {
  const connected = ref(false);
  const connecting = ref(true);
  const mode = ref<ShellMode>("daily");
  const generating = ref(false);
  const ttsEnabled = ref(false);
  const observerActive = ref(false);
  const observerSource = ref("");
  const notice = ref("Echo 正在连接…");

  const connectionLabel = computed(() =>
    connected.value ? "在线" : connecting.value ? "连接中" : "离线",
  );

  async function setMode(next: ShellMode): Promise<void> {
    if (next === mode.value) return;
    await desktop.setShellMode(next);
    mode.value = next;
  }

  function setConnected(value: boolean): void {
    connected.value = value;
    connecting.value = false;
    notice.value = value ? "Echo 已上线" : "连接已断开，正在重连…";
  }

  return {
    connected,
    connecting,
    mode,
    generating,
    ttsEnabled,
    observerActive,
    observerSource,
    notice,
    connectionLabel,
    setMode,
    setConnected,
  };
});
