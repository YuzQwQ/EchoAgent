<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import DailyView from "./components/daily/DailyView.vue";
import WorkbenchView from "./components/workbench/WorkbenchView.vue";
import SettingsDialog from "./components/settings/SettingsDialog.vue";
import ControlLeaseDialog from "./components/shared/ControlLeaseDialog.vue";
import ToolConfirmationDialog from "./components/shared/ToolConfirmationDialog.vue";
import CaptureSourceDialog from "./components/shared/CaptureSourceDialog.vue";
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
import type { ObservationNotice } from "./types/messages";

const runtime = useRuntimeStore();
const session = useSessionStore();
const settings = useSettingsStore();
const trace = useTraceStore();
const confirmation = useConfirmationStore();
const control = useControlStore();
const serviceWarning = ref<{ service?: string; message: string } | null>(null);
const observationNotice = ref<ObservationNotice | null>(null);
const observationInvalidation = ref<{ message: string } | null>(null);

const client = new AgentClient({
  getServerAddress: () => settings.values.serverAddress,
  getAccessToken: () => settings.values.accessToken,
  getAdminToken: () => settings.values.adminToken,
});
session.bindClient(client);
control.bindClient(client);
const audioPlayer = new AudioPlayer();
const voiceRecorder = new VoiceRecorder(client, () => runtime.ttsEnabled);
const observer = new ScreenObserver(
  client,
  (source) => {
    runtime.observerActive = !!source;
    runtime.observerSource = source
      ? `${source.kind === "window" ? "窗口" : "显示器"}：${source.name}`
      : "";
  },
  (notice) => (observationNotice.value = notice),
  (message) => (observationInvalidation.value = { message }),
);
const unsubscribeCapture = desktop.onCaptureRevoked(() => observer.stop());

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
      serviceWarning.value = null;
      runtime.setConnected(true);
      control.setConnected(true);
      break;
    case "disconnected":
      if (runtime.connected) observer.invalidateConnection();
      runtime.setConnected(false);
      control.setConnected(false);
      confirmation.clear();
      void restoreVisualExecutionHandoff();
      break;
    case "user_input":
      session.addUserInput(event.content);
      break;
    case "assistant_start":
      audioPlayer.reset();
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
      if (confirmation.resolving) confirmation.clear();
      control.finishAgentTurn();
      void restoreVisualExecutionHandoff();
      break;
    case "service_warning":
      serviceWarning.value = { service: event.service, message: event.message };
      session.add("system", event.message);
      trace.add({
        type: "trace_event",
        event: "service_warning",
        level: "warning",
        message: event.message,
        service: event.service,
        error_type: event.errorType,
      });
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
      if (serviceWarning.value?.service === "tts") serviceWarning.value = null;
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
  desktop.updateTraceWindow(trace.windowPayload());
});
const unsubscribeTraceClosed = desktop.onTraceWindowClosed(() => {
  trace.detached = false;
});
const unsubscribeTraceClear = desktop.onTraceWindowClearRequest(() => {
  trace.clear();
  desktop.updateTraceWindow(trace.windowPayload());
});

onMounted(() => void client.connect());
const reconnect = () => {
  observer.invalidateConnection();
  runtime.setConnected(false);
  void client.connect();
};
window.addEventListener("echo-settings-saved", reconnect);
onBeforeUnmount(() => {
  void restoreVisualExecutionHandoff();
  unsubscribeAgent();
  unsubscribeCapture();
  unsubscribeTraceReady();
  unsubscribeTraceClosed();
  unsubscribeTraceClear();
  observer.dispose();
  client.disconnect();
  window.removeEventListener("echo-settings-saved", reconnect);
  audioPlayer.reset();
});
</script>

<template>
  <main
    class="echo-shell"
    :class="[`is-${runtime.mode}`, { 'is-observing': runtime.observerActive }]"
  >
    <Transition name="shell-mode" mode="out-in">
      <DailyView v-if="runtime.mode === 'daily'" key="daily" />
      <WorkbenchView v-else key="workbench" />
    </Transition>
    <SettingsDialog />
    <div v-if="serviceWarning" class="service-notice" role="status">
      <span>{{ serviceWarning.message }}</span>
      <button type="button" @click="serviceWarning = null">知道了</button>
    </div>
    <CaptureSourceDialog
      :observation-notice="observationNotice"
      :observation-invalidation="observationInvalidation"
      @dismiss-observation-notice="observationNotice = null"
    />
    <ControlLeaseDialog />
    <ToolConfirmationDialog @resolve="resolveToolConfirmation" />
  </main>
</template>
