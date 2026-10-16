<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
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
import ControlStatusIndicator from "./ControlStatusIndicator.vue";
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
const menuVisible = ref(true);
const dragHintVisible = ref(false);
const bubbleVisible = ref(false);
const userBubbleVisible = ref(false);
const userBubbleText = ref("");
const spokenText = ref("");
const typingActive = ref(false);
const latestAssistant = computed(() =>
  [...session.messages]
    .reverse()
    .find((message) => message.role === "assistant"),
);
const menuPinned = computed(
  () =>
    inputOpen.value || historyOpen.value || moreOpen.value || recording.value,
);

const MENU_IDLE_MS = 2800;
const BUBBLE_HOLD_MS = 6500;
const USER_BUBBLE_HOLD_MS = 4200;
let menuTimer: number | null = null;
let bubbleTimer: number | null = null;
let userBubbleTimer: number | null = null;
let typeTimer: number | null = null;
let unsubscribeDragPointer = () => {};
let activeMessageId = "";
let targetText = "";
let responseComplete = false;

function clearTimer(timer: number | null): void {
  if (timer !== null) window.clearTimeout(timer);
}

function scheduleMenuHide(): void {
  clearTimer(menuTimer);
  if (menuPinned.value) return;
  menuTimer = window.setTimeout(() => {
    if (!menuPinned.value) menuVisible.value = false;
  }, MENU_IDLE_MS);
}

function revealMenu(): void {
  menuVisible.value = true;
  scheduleMenuHide();
}

function handleDailyPointerMove(event: PointerEvent): void {
  const bounds = (event.currentTarget as HTMLElement).getBoundingClientRect();
  dragHintVisible.value = event.clientY <= 88;
  if (bounds.bottom - event.clientY <= 140) revealMenu();
}

function scheduleBubbleHide(): void {
  clearTimer(bubbleTimer);
  bubbleTimer = window.setTimeout(() => {
    if (!runtime.generating) bubbleVisible.value = false;
  }, BUBBLE_HOLD_MS);
}

function showUserBubble(content: string): void {
  clearTimer(userBubbleTimer);
  userBubbleText.value = content;
  userBubbleVisible.value = true;
  userBubbleTimer = window.setTimeout(() => {
    userBubbleVisible.value = false;
  }, USER_BUBBLE_HOLD_MS);
}

function characterDelay(character: string): number {
  if (character === "\n") return 90;
  if (/[。！？!?]/.test(character)) return 150;
  if (/[，、；;：:,]/.test(character)) return 85;
  return 30;
}

function playNextCharacter(): void {
  clearTimer(typeTimer);
  if (spokenText.value.length < targetText.length) {
    typingActive.value = true;
    const character = targetText.charAt(spokenText.value.length);
    spokenText.value += character;
    typeTimer = window.setTimeout(playNextCharacter, characterDelay(character));
    return;
  }
  typeTimer = null;
  typingActive.value = false;
  if (responseComplete) scheduleBubbleHide();
}

function syncSpokenReply(): void {
  const message = latestAssistant.value;
  if (!message) return;
  if (message.id !== activeMessageId) {
    clearTimer(typeTimer);
    typeTimer = null;
    typingActive.value = false;
    clearTimer(bubbleTimer);
    activeMessageId = message.id;
    spokenText.value = "";
    targetText = "";
  }
  targetText = message.content;
  responseComplete = message.state !== "streaming";
  bubbleVisible.value = true;
  if (typeTimer === null) playNextCharacter();
}

watch(() => {
  const message = latestAssistant.value;
  return message
    ? `${message.id}\u0000${message.state}\u0000${message.content}`
    : "";
}, syncSpokenReply);

watch(
  () => {
    const message = [...session.messages]
      .reverse()
      .find((item) => item.role === "user");
    return message ? `${message.id}\u0000${message.content}` : "";
  },
  (snapshot) => {
    if (!snapshot) return;
    showUserBubble(snapshot.slice(snapshot.indexOf("\u0000") + 1));
  },
);

watch(menuPinned, (pinned) => {
  if (pinned) {
    clearTimer(menuTimer);
    menuVisible.value = true;
  } else {
    scheduleMenuHide();
  }
});

onMounted(() => {
  scheduleMenuHide();
  unsubscribeDragPointer = desktop.onGlobalMouseMove((point) => {
    const x = Number(point.x);
    const y = Number(point.y);
    dragHintVisible.value =
      x >= 0 && x <= window.innerWidth && y >= 0 && y <= 88;
  });
});
onBeforeUnmount(() => {
  clearTimer(menuTimer);
  clearTimer(bubbleTimer);
  clearTimer(userBubbleTimer);
  clearTimer(typeTimer);
  unsubscribeDragPointer();
});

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
  <section class="daily-view" @pointermove="handleDailyPointerMove">
    <div
      class="daily-drag-region drag-region"
      :class="{ 'is-pointer-near': dragHintVisible }"
      aria-hidden="true"
    />
    <Live2DStage />
    <ControlStatusIndicator />

    <div class="daily-menu-hotzone" @pointerenter="revealMenu" />
    <div class="daily-bottom" @pointerenter="revealMenu">
      <div
        class="user-message-surface"
        :class="{ 'is-visible': userBubbleVisible }"
        aria-live="polite"
      >
        {{ userBubbleText }}
      </div>
      <div
        class="subtitle-surface"
        :class="{
          speaking: runtime.generating || typingActive,
          'is-visible': bubbleVisible,
        }"
        aria-live="polite"
      >
        <span>{{ spokenText || (runtime.generating ? "…" : "") }}</span>
        <span
          v-if="bubbleVisible && (runtime.generating || typingActive)"
          class="speech-caret"
          aria-hidden="true"
        />
      </div>
      <Transition name="composer-reveal">
        <ComposerBox v-if="inputOpen" compact @sent="inputOpen = false" />
      </Transition>
      <Transition name="popover">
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
      </Transition>
      <nav
        class="daily-toolbar"
        :class="{ 'is-visible': menuVisible }"
        aria-label="日常模式工具栏"
      >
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

    <Transition name="popover">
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
    </Transition>
  </section>
</template>
