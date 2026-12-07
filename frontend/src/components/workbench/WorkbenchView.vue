<script setup lang="ts">
import { computed, ref } from "vue";
import {
  BrainCircuit,
  Clipboard,
  Eye,
  Gamepad2,
  ListChecks,
  MessageSquareText,
  PanelRightOpen,
  Settings,
  Terminal,
  Trash2,
  Wrench,
} from "lucide-vue-next";
import ComposerBox from "../shared/ComposerBox.vue";
import ConnectionBadge from "../shared/ConnectionBadge.vue";
import ConversationView from "./ConversationView.vue";
import ControlPanel from "./ControlPanel.vue";
import LearningReview from "./LearningReview.vue";
import TaskPanel from "./TaskPanel.vue";
import ToolActivity from "./ToolActivity.vue";
import TracePanel from "./TracePanel.vue";
import { desktop } from "../../services/electronBridge";
import { useControlStore } from "../../stores/control";
import { useRuntimeStore } from "../../stores/runtime";
import { useSessionStore } from "../../stores/session";
import { useTaskStore } from "../../stores/tasks";
import { useTraceStore } from "../../stores/trace";

type View =
  "conversation" | "tools" | "control" | "learning" | "tasks" | "trace";
const runtime = useRuntimeStore();
const session = useSessionStore();
const tasks = useTaskStore();
const trace = useTraceStore();
const control = useControlStore();
const view = ref<View>("conversation");
const activeTaskCount = computed(
  () =>
    tasks.items.filter((task) =>
      ["queued", "running", "waiting_confirmation"].includes(task.status),
    ).length,
);
const title = computed(
  () =>
    ({
      conversation: "当前会话",
      tools: "工具活动",
      control: "窗口控制",
      learning: "学习审核",
      tasks: "后台任务",
      trace: "运行日志",
    })[view.value],
);
const controlStateLabel = computed(
  () =>
    ({
      awaiting_confirmation: "等待授权",
      running: "运行中",
      paused: "已暂停",
      stopping: "正在停止",
      stopped: "已停止",
      completed: "已完成",
      failed: "失败",
    })[control.session?.state || "stopped"],
);

async function copyTurn(): Promise<void> {
  const text = session.currentTurnText();
  if (text) await navigator.clipboard.writeText(text);
}
function openSettings(): void {
  window.dispatchEvent(new Event("echo-open-settings"));
}
function openWindowInventory(): void {
  window.dispatchEvent(new Event("echo-select-capture-source"));
}
</script>

<template>
  <section class="workbench-view">
    <header class="workbench-titlebar drag-region">
      <div class="workbench-brand">
        <span class="brand-mark">E</span>
        <div><strong>Echo</strong><small>工作台</small></div>
      </div>
      <div class="workbench-heading">
        <strong>{{ title }}</strong
        ><ConnectionBadge />
      </div>
      <button
        class="titlebar-command no-drag"
        type="button"
        @click="runtime.setMode('daily')"
      >
        <PanelRightOpen :size="17" /><span>返回日常模式</span>
      </button>
    </header>

    <div class="workbench-layout">
      <aside class="workbench-sidebar">
        <nav>
          <button
            :class="{ active: view === 'conversation' }"
            @click="view = 'conversation'"
          >
            <MessageSquareText :size="18" /><span>会话</span>
          </button>
          <button :class="{ active: view === 'tools' }" @click="view = 'tools'">
            <Wrench :size="18" /><span>工具活动</span>
          </button>
          <button
            class="control-nav-button"
            :class="{ active: view === 'control', live: control.active }"
            @click="view = 'control'"
          >
            <Gamepad2 :size="18" /><span>窗口控制</span>
            <i v-if="control.active" aria-label="控制会话活动中" />
          </button>
          <button
            :class="{ active: view === 'learning' }"
            @click="view = 'learning'"
          >
            <BrainCircuit :size="18" /><span>学习审核</span>
          </button>
          <button :class="{ active: view === 'tasks' }" @click="view = 'tasks'">
            <ListChecks :size="18" /><span>任务</span>
            <b v-if="activeTaskCount">{{ Math.min(activeTaskCount, 99) }}</b>
          </button>
          <button :class="{ active: view === 'trace' }" @click="view = 'trace'">
            <Terminal :size="18" /><span>运行日志</span>
            <b v-if="trace.events.length">{{
              Math.min(trace.events.length, 99)
            }}</b>
          </button>
        </nav>
        <div class="sidebar-footer">
          <button
            v-if="desktop.isElectron"
            type="button"
            @click="openWindowInventory"
          >
            <Eye :size="18" /><span>窗口清单</span>
          </button>
          <button @click="openSettings">
            <Settings :size="18" /><span>设置</span>
          </button>
        </div>
      </aside>

      <main class="workbench-main">
        <header v-if="view !== 'trace'" class="view-toolbar">
          <div>
            <strong>{{ title }}</strong>
            <span v-if="view === 'conversation'"
              >{{ session.messages.length }} 条消息</span
            >
            <span v-else-if="view === 'tasks'">
              {{ tasks.items.length }} 项，{{ activeTaskCount }} 项进行中
            </span>
            <span v-else-if="view === 'control' && control.session">
              {{ control.session.target }} · {{ controlStateLabel }}
            </span>
          </div>
          <div v-if="view === 'conversation'" class="toolbar-actions">
            <button
              title="复制本轮"
              aria-label="复制本轮对话"
              @click="copyTurn"
            >
              <Clipboard :size="16" />
            </button>
            <button
              title="清空显示历史"
              aria-label="清空显示历史"
              @click="session.clear"
            >
              <Trash2 :size="16" />
            </button>
          </div>
        </header>
        <ConversationView v-if="view === 'conversation'" />
        <ToolActivity v-else-if="view === 'tools'" />
        <ControlPanel v-else-if="view === 'control'" />
        <LearningReview v-else-if="view === 'learning'" />
        <TaskPanel v-else-if="view === 'tasks'" />
        <TracePanel v-else />
        <footer v-if="view === 'conversation'" class="workbench-composer">
          <ComposerBox placeholder="输入消息，Enter 发送，Shift+Enter 换行" />
        </footer>
      </main>
    </div>
  </section>
</template>
