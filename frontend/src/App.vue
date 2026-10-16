<script setup lang="ts">
import { onBeforeUnmount, onMounted } from "vue";
import DailyView from "./components/daily/DailyView.vue";
import WorkbenchView from "./components/workbench/WorkbenchView.vue";
import SettingsDialog from "./components/settings/SettingsDialog.vue";
import ControlLeaseDialog from "./components/shared/ControlLeaseDialog.vue";
import ToolConfirmationDialog from "./components/shared/ToolConfirmationDialog.vue";
import { AgentClient } from "./services/agentClient";
import { AudioPlayer } from "./services/audioPlayer";
import { ScreenObserver } from "./services/screenObserver";
import { VoiceRecorder } from "./services/voiceRecorder";
import { desktop } from "./services/electronBridge";
import { useConfirmationStore } from "./stores/confirmation";
import { controlConversationNotice, useControlStore } from "./stores/control";
import { useRuntimeStore } from "./stores/runtime";
import { useSessionStore } from "./stores/session";
import { useSettingsStore } from "./stores/settings";
import { useTraceStore } from "./stores/trace";

const runtime = useRuntimeStore();
const session = useSessionStore();
const settings = useSettingsStore();
const trace = useTraceStore();
const confirmation = useConfirmationStore();
const control = useControlStore();

const client = new AgentClient({
  getServerAddress: () => settings.values.serverAddress,
  getAccessToken: () => settings.values.accessToken,
  getAdminToken: () => settings.values.adminToken,
});
session.bindClient(client);
control.bindClient(client);
const audioPlayer = new AudioPlayer();
const voiceRecorder = new VoiceRecorder(client, () => runtime.ttsEnabled);
const observer = new ScreenObserver(client, () =>
  settings.values.observerMode === "terraria" ? "Terraria" : "General",
);

window.echoRuntime = { client, voiceRecorder, observer, audioPlayer };
let visualExecutionHandoffActive = false;

async function restoreVisualExecutionHandoff(): Promise<void> {
  if (!visualExecutionHandoffActive) return;
  visualExecutionHandoffActive = false;
  await desktop.restoreVisualExecution();
}

const unsubscribeAgent = client.subscribe((event) => {
  switch (event.type) {
    case "connected":
      runtime.setConnected(true);
      control.setConnected(true);
      break;
    case "disconnected":
      runtime.setConnected(false);
      control.setConnected(false);
      confirmation.clear();
      void restoreVisualExecutionHandoff();
      break;
    case "user_input":
      session.addUserInput(event.content);
      break;
    case "assistant_start":
      void restoreVisualExecutionHandoff();
      session.startAssistant();
      break;
    case "assistant_chunk":
      session.appendAssistant(event.content);
      break;
    case "assistant_done":
      session.finishAssistant();
      control.finishAgentTurn();
      if (confirmation.resolving) confirmation.clear();
      void restoreVisualExecutionHandoff();
      break;
    case "trace_event":
      trace.add(event.event);
      control.applyTrace(event.event);
      if (
        event.event.event === "tool_result" &&
        event.event.tool === "execute_window_action"
      ) {
        void restoreVisualExecutionHandoff();
      }
      break;
    case "tool_confirmation_required":
      confirmation.set(event.request);
      break;
    case "control_lease_confirmation_required":
      control.setPendingLease(event.request);
      break;
    case "control_event":
      control.applyEvent(event.event);
      {
        const notice = controlConversationNotice(event.event);
        if (notice) session.add("system", notice);
      }
      break;
    case "tool_confirmation_error":
      if (["approving", "denying"].includes(control.mutation))
        control.fail(event.message);
      else confirmation.fail(event.message);
      void restoreVisualExecutionHandoff();
      break;
    case "error":
      session.failAssistant(event.message);
      void restoreVisualExecutionHandoff();
      break;
    case "diagnostic":
      if (event.message.includes("控制"))
        control.recordDiagnostic(event.message);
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

async function resolveToolConfirmation(approved: boolean): Promise<void> {
  const request = confirmation.beginResolve();
  if (!request) return;
  if (approved && request.tool === "execute_window_action") {
    if (!(await desktop.prepareVisualExecution())) {
      confirmation.fail("Echo 无法安全让出窗口焦点，未发送执行授权");
      return;
    }
    visualExecutionHandoffActive = true;
  }
  if (!client.sendToolConfirmation(request.confirmationId, approved)) {
    confirmation.fail("连接不可用，未发送确认决定");
    await restoreVisualExecutionHandoff();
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
  void restoreVisualExecutionHandoff();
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
    <ControlLeaseDialog />
    <ToolConfirmationDialog @resolve="resolveToolConfirmation" />
  </main>
</template>
