<script setup lang="ts">
import { computed, ref } from "vue";
import {
  Clock3,
  Eye,
  Film,
  Keyboard,
  Mic,
  MoreHorizontal,
  Settings,
  SlidersHorizontal,
  Volume2,
  VolumeX,
  X,
} from "lucide-vue-next";
import AppIconButton from "../shared/AppIconButton.vue";
import ComposerBox from "../shared/ComposerBox.vue";
import ConnectionBadge from "../shared/ConnectionBadge.vue";
import Live2DStage from "./Live2DStage.vue";
import { desktop } from "../../services/electronBridge";
import { useRuntimeStore } from "../../stores/runtime";
import { useSessionStore } from "../../stores/session";

const runtime = useRuntimeStore();
const session = useSessionStore();
const inputOpen = ref(false);
const historyOpen = ref(false);
const moreOpen = ref(false);
const recording = ref(false);
const latestAssistant = computed(
  () =>
    [...session.messages]
      .reverse()
      .find((message) => message.role === "assistant")?.content ||
    runtime.notice,
);

function openSettings(): void {
  window.dispatchEvent(new Event("echo-open-settings"));
}
function openMotionWindow(): void {
  window.dispatchEvent(new Event("echo-open-motion-window"));
}
async function startRecording(event: PointerEvent): Promise<void> {
  event.preventDefault();
  recording.value = await window.echoRuntime.voiceRecorder.start();
  if (recording.value) runtime.notice = "正在听…";
}
async function stopRecording(): Promise<void> {
  if (!recording.value) return;
  recording.value = false;
  runtime.notice = "正在识别…";
  await window.echoRuntime.voiceRecorder.stop();
}
async function toggleObserver(): Promise<void> {
  if (runtime.observerActive) {
    window.echoRuntime.observer.stop();
    runtime.observerActive = false;
    runtime.notice = "观察模式已关闭";
    return;
  }
  try {
    await window.echoRuntime.observer.start();
    runtime.observerActive = true;
    runtime.notice = "Echo 正在观察屏幕变化";
  } catch (cause) {
    runtime.notice = cause instanceof Error ? cause.message : String(cause);
  }
}
</script>

<template>
  <section class="daily-view">
    <div class="daily-drag-region drag-region">
      <div class="daily-brand">
        <span class="brand-mark">E</span><span>Echo</span>
      </div>
      <ConnectionBadge />
    </div>
    <Live2DStage />

    <div class="daily-bottom">
      <div class="subtitle-surface" :class="{ speaking: runtime.generating }">
        {{ latestAssistant }}
      </div>
      <ComposerBox v-if="inputOpen" compact @sent="inputOpen = false" />
      <div v-if="moreOpen" class="daily-action-menu no-drag">
        <button
          @click="
            openMotionWindow();
            moreOpen = false;
          "
        >
          <Film :size="17" /><span>动作演示</span>
        </button>
        <button
          @click="
            openSettings();
            moreOpen = false;
          "
        >
          <Settings :size="17" /><span>设置</span>
        </button>
      </div>
      <nav class="daily-toolbar" aria-label="日常模式工具栏">
        <AppIconButton
          label="输入文字"
          :icon="Keyboard"
          :active="inputOpen"
          @click="inputOpen = !inputOpen"
        />
        <AppIconButton
          label="按住说话"
          :icon="Mic"
          :active="recording"
          @pointerdown="startRecording"
          @pointerup="stopRecording"
          @pointerleave="stopRecording"
        />
        <AppIconButton
          label="观察模式"
          :icon="Eye"
          :active="runtime.observerActive"
          @click="toggleObserver"
        />
        <AppIconButton
          label="近期历史"
          :icon="Clock3"
          :active="historyOpen"
          @click="historyOpen = !historyOpen"
        />
        <span class="toolbar-divider" />
        <AppIconButton
          label="打开工作台"
          :icon="SlidersHorizontal"
          @click="runtime.setMode('workbench')"
        />
        <AppIconButton
          label="语音回复"
          :icon="runtime.ttsEnabled ? Volume2 : VolumeX"
          :active="runtime.ttsEnabled"
          @click="runtime.ttsEnabled = !runtime.ttsEnabled"
        />
        <AppIconButton
          label="更多"
          :icon="MoreHorizontal"
          :active="moreOpen"
          @click="moreOpen = !moreOpen"
        />
        <AppIconButton
          label="退出 Echo"
          :icon="X"
          danger
          @click="desktop.closeApp"
        />
      </nav>
    </div>

    <aside v-if="historyOpen" class="recent-popover no-drag">
      <header>
        <strong>近期对话</strong
        ><button aria-label="关闭近期对话" @click="historyOpen = false">
          <X :size="16" />
        </button>
      </header>
      <div v-if="!session.recentMessages.length" class="empty-copy">
        还没有对话
      </div>
      <div
        v-for="message in session.recentMessages"
        :key="message.id"
        class="recent-message"
        :class="message.role"
      >
        <span>{{
          message.role === "user"
            ? "我"
            : message.role === "assistant"
              ? "Echo"
              : "系统"
        }}</span>
        <p>{{ message.content }}</p>
      </div>
    </aside>
  </section>
</template>
