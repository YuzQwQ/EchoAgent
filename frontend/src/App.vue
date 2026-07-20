<script setup lang="ts">
import { onBeforeUnmount, onMounted } from "vue";
import DailyView from "./components/daily/DailyView.vue";
import WorkbenchView from "./components/workbench/WorkbenchView.vue";
import SettingsDialog from "./components/settings/SettingsDialog.vue";
import ToolConfirmationDialog from "./components/shared/ToolConfirmationDialog.vue";
import { AgentClient } from "./services/agentClient";
import { AudioPlayer } from "./services/audioPlayer";
import { ScreenObserver } from "./services/screenObserver";
import { VoiceRecorder } from "./services/voiceRecorder";
import { desktop } from "./services/electronBridge";
import { useConfirmationStore } from "./stores/confirmation";
import { useRuntimeStore } from "./stores/runtime";
import { useSessionStore } from "./stores/session";
import { useSettingsStore } from "./stores/settings";
import { useTraceStore } from "./stores/trace";

const runtime = useRuntimeStore();
const session = useSessionStore();
const settings = useSettingsStore();
const trace = useTraceStore();
const confirmation = useConfirmationStore();

const client = new AgentClient({
  getServerAddress: () => settings.values.serverAddress,
  getAccessToken: () => settings.values.accessToken,
  getAdminToken: () => settings.values.adminToken,
});
session.bindClient(client);
const audioPlayer = new AudioPlayer();
const voiceRecorder = new VoiceRecorder(client, () => runtime.ttsEnabled);
const observer = new ScreenObserver(client, () =>
  settings.values.observerMode === "terraria" ? "Terraria" : "General",
);

window.echoRuntime = { client, voiceRecorder, observer, audioPlayer };

const unsubscribeAgent = client.subscribe((event) => {
  switch (event.type) {
    case "connected":
      runtime.setConnected(true);
      break;
    case "disconnected":
      runtime.setConnected(false);
      confirmation.clear();
      break;
    case "user_input":
      session.addUserInput(event.content);
      break;
    case "assistant_start":
      session.startAssistant();
      break;
    case "assistant_chunk":
      session.appendAssistant(event.content);
      break;
    case "assistant_done":
      session.finishAssistant();
      if (confirmation.resolving) confirmation.clear();
      break;
    case "trace_event":
      trace.add(event.event);
      break;
    case "tool_confirmation_required":
      confirmation.set(event.request);
      break;
    case "tool_confirmation_error":
      confirmation.fail(event.message);
      break;
    case "error":
      session.failAssistant(event.message);
      break;
    case "diagnostic":
      trace.add({
        type: "trace_event",
        event: "frontend_diagnostic",
        level: "debug",
        message: event.message,
      });
      break;
    case "emotion":
      window.dispatchEvent(
        new CustomEvent("echo-emotion", { detail: event.emotion }),
      );
      break;
    case "audio_stream":
      if (runtime.ttsEnabled)
        audioPlayer.enqueue(event.sequenceId, event.content);
      break;
    case "audio":
      if (runtime.ttsEnabled) audioPlayer.playSingle(event.content);
      break;
  }
});

function resolveToolConfirmation(approved: boolean): void {
  const request = confirmation.beginResolve();
  if (!request) return;
  if (!client.sendToolConfirmation(request.confirmationId, approved)) {
    confirmation.fail("连接不可用，未发送确认决定");
  }
}

const unsubscribeTraceReady = desktop.onTraceWindowReady(() => {
  desktop.updateTraceWindow({ events: trace.events });
});
const unsubscribeTraceClosed = desktop.onTraceWindowClosed(() => {
  trace.detached = false;
});
const unsubscribeTraceClear = desktop.onTraceWindowClearRequest(() =>
  trace.clear(),
);

onMounted(() => void client.connect());
const reconnect = () => void client.connect();
window.addEventListener("echo-settings-saved", reconnect);
onBeforeUnmount(() => {
  unsubscribeAgent();
  unsubscribeTraceReady();
  unsubscribeTraceClosed();
  unsubscribeTraceClear();
  client.disconnect();
  window.removeEventListener("echo-settings-saved", reconnect);
  observer.stop();
  audioPlayer.reset();
});
</script>

<template>
  <main class="echo-shell" :class="`is-${runtime.mode}`">
    <Transition name="shell-mode" mode="out-in">
      <DailyView v-if="runtime.mode === 'daily'" key="daily" />
      <WorkbenchView v-else key="workbench" />
    </Transition>
    <SettingsDialog />
    <ToolConfirmationDialog @resolve="resolveToolConfirmation" />
  </main>
</template>
