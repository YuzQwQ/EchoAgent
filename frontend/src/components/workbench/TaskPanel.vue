<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import {
  Ban,
  Check,
  CheckCircle2,
  Clock3,
  LoaderCircle,
  Play,
  RefreshCw,
  ShieldAlert,
  X,
  XCircle,
} from "lucide-vue-next";
import { useTaskStore } from "../../stores/tasks";
import type { OneShotTask, TaskStatus } from "../../types/tasks";

const tasks = useTaskStore();
const title = ref("");
const prompt = ref("");
const activeCount = computed(
  () =>
    tasks.items.filter((task) =>
      ["queued", "running", "waiting_confirmation"].includes(task.status),
    ).length,
);

const statusLabels: Record<TaskStatus, string> = {
  queued: "排队中",
  running: "运行中",
  waiting_confirmation: "待确认",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

function formatTime(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString("zh-CN", { hour12: false });
}

function canCancel(task: OneShotTask): boolean {
  return ["queued", "running", "waiting_confirmation"].includes(task.status);
}

function isMutating(taskId: string): boolean {
  return tasks.mutatingIds.includes(taskId);
}

async function submit(): Promise<void> {
  const submittedPrompt = prompt.value.trim();
  if (!submittedPrompt) return;
  const ok = await tasks.create({
    prompt: submittedPrompt,
    title: title.value.trim() || undefined,
  });
  if (ok) {
    title.value = "";
    prompt.value = "";
  }
}

onMounted(() => tasks.startPolling());
onBeforeUnmount(() => tasks.stopPolling());
</script>

<template>
  <section class="task-panel">
    <p class="task-lifetime-note">
      任务记录和结果仅在本次后端运行期间保留，重启后清空，且不会自动续跑。需要保留的结果请及时复制。
    </p>
    <form class="task-create" @submit.prevent="submit">
      <div class="task-create-fields">
        <input
          v-model="title"
          maxlength="120"
          aria-label="任务标题"
          placeholder="任务标题（可选）"
        />
        <textarea
          v-model="prompt"
          maxlength="8000"
          rows="4"
          aria-label="任务内容"
          placeholder="输入任务内容"
        />
      </div>
      <button
        class="task-submit"
        type="submit"
        :disabled="tasks.creating || !prompt.trim()"
      >
        <LoaderCircle v-if="tasks.creating" :size="16" class="spinning" />
        <Play v-else :size="16" />
        <span>开始任务</span>
      </button>
    </form>

    <div class="task-summary">
      <span>{{ tasks.items.length }} 项任务</span>
      <span v-if="activeCount">{{ activeCount }} 项进行中</span>
      <button
        type="button"
        title="刷新任务"
        aria-label="刷新任务"
        :disabled="tasks.loading"
        @click="tasks.reload()"
      >
        <RefreshCw :size="15" :class="{ spinning: tasks.loading }" />
      </button>
    </div>

    <p v-if="tasks.error" class="task-error" role="alert">
      {{ tasks.error }}
    </p>

    <div v-if="tasks.loading && !tasks.items.length" class="task-empty">
      <LoaderCircle :size="22" class="spinning" />
      <span>正在读取任务</span>
    </div>
    <div v-else-if="!tasks.items.length" class="task-empty">
      <Clock3 :size="24" />
      <strong>尚无任务</strong>
    </div>
    <div v-else class="task-list" aria-live="polite">
      <article
        v-for="task in tasks.items"
        :key="task.id"
        class="task-row"
        :class="'is-' + task.status"
      >
        <header>
          <div class="task-title">
            <LoaderCircle
              v-if="task.status === 'running'"
              :size="17"
              class="spinning"
            />
            <Clock3 v-else-if="task.status === 'queued'" :size="17" />
            <ShieldAlert
              v-else-if="task.status === 'waiting_confirmation'"
              :size="17"
            />
            <CheckCircle2 v-else-if="task.status === 'completed'" :size="17" />
            <XCircle v-else-if="task.status === 'failed'" :size="17" />
            <Ban v-else :size="17" />
            <strong>{{ task.title }}</strong>
          </div>
          <span class="task-status" :class="task.status">
            {{ statusLabels[task.status] }}
          </span>
        </header>

        <p class="task-prompt">{{ task.prompt_preview }}</p>
        <div class="task-meta">
          <span>{{ formatTime(task.updated_at) }}</span>
          <code>{{ task.id }}</code>
        </div>
        <p v-if="task.activity" class="task-activity">{{ task.activity }}</p>

        <section
          v-if="task.status === 'waiting_confirmation' && task.confirmation"
          class="task-confirmation"
        >
          <div>
            <ShieldAlert :size="16" />
            <strong>{{ task.confirmation.tool || "受保护工具" }}</strong>
            <code v-if="task.confirmation.action">
              {{ task.confirmation.action }}
            </code>
          </div>
          <p>{{ task.confirmation.message || "该操作需要确认" }}</p>
          <small v-if="task.confirmation.target">
            {{ task.confirmation.target }}
          </small>
          <footer>
            <button
              class="allow"
              type="button"
              :disabled="isMutating(task.id)"
              @click="tasks.resolveConfirmation(task, true)"
            >
              <Check :size="15" /><span>允许一次</span>
            </button>
            <button
              class="deny"
              type="button"
              :disabled="isMutating(task.id)"
              @click="tasks.resolveConfirmation(task, false)"
            >
              <X :size="15" /><span>拒绝</span>
            </button>
          </footer>
        </section>

        <pre v-if="task.status === 'completed'" class="task-result">{{
          task.result
        }}</pre>
        <p v-else-if="task.status === 'failed'" class="task-failure">
          {{ task.error }}
          <code v-if="task.error_type">{{ task.error_type }}</code>
        </p>

        <footer v-if="canCancel(task)" class="task-actions">
          <button
            type="button"
            :disabled="isMutating(task.id)"
            @click="tasks.cancel(task.id)"
          >
            <X :size="15" /><span>取消任务</span>
          </button>
        </footer>
      </article>
    </div>
  </section>
</template>

<style scoped>
.task-panel {
  min-height: 0;
  overflow-y: auto;
  background: var(--color-surface);
}

.task-lifetime-note {
  margin: 0;
  padding: 10px 18px;
  color: var(--color-text-muted);
  font-size: 12px;
  line-height: 1.6;
}
.task-create {
  position: sticky;
  z-index: 3;
  top: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  gap: 10px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--color-border);
  background: rgba(255, 255, 255, 0.96);
  backdrop-filter: blur(12px);
}
.task-create-fields {
  display: grid;
  gap: 7px;
}
.task-create input,
.task-create textarea {
  width: 100%;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  outline: none;
  background: var(--color-surface-soft);
  color: var(--color-text);
}
.task-create input {
  height: 34px;
  padding: 0 10px;
}
.task-create textarea {
  min-height: 76px;
  max-height: 160px;
  resize: vertical;
  padding: 9px 10px;
  line-height: 1.5;
}
.task-create input:focus,
.task-create textarea:focus {
  border-color: var(--color-brand);
  background: var(--color-surface);
}
.task-submit,
.task-summary button,
.task-actions button,
.task-confirmation button {
  border: 0;
  cursor: pointer;
}
.task-submit {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 36px;
  padding: 0 13px;
  border-radius: 6px;
  background: var(--color-brand);
  color: white;
  font-size: 12px;
  font-weight: 600;
}
.task-submit:hover {
  background: var(--color-brand-hover);
}
.task-submit:disabled,
.task-summary button:disabled,
.task-actions button:disabled,
.task-confirmation button:disabled {
  cursor: default;
  opacity: 0.45;
}
.task-summary {
  display: flex;
  align-items: center;
  gap: 10px;
  width: min(840px, calc(100% - 36px));
  margin: 12px auto 0;
  color: var(--color-text-muted);
  font-size: 11px;
}
.task-summary button {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  margin-left: auto;
  border-radius: 5px;
  background: transparent;
}
.task-summary button:hover {
  background: var(--color-surface-soft);
}
.task-error {
  width: min(840px, calc(100% - 36px));
  margin: 8px auto 0;
  padding: 9px 11px;
  border-radius: 5px;
  background: var(--color-error-soft);
  color: var(--color-error);
  font-size: 12px;
}
.task-empty {
  min-height: 250px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--color-text-muted);
}
.task-list {
  width: min(840px, calc(100% - 36px));
  margin: 5px auto 30px;
}
.task-row {
  padding: 16px 0;
  border-bottom: 1px solid var(--color-border);
}
.task-row > header,
.task-title,
.task-meta,
.task-actions,
.task-confirmation > div,
.task-confirmation footer {
  display: flex;
  align-items: center;
}
.task-row > header {
  justify-content: space-between;
  gap: 12px;
}
.task-title {
  min-width: 0;
  gap: 8px;
}
.task-title strong {
  overflow-wrap: anywhere;
}
.task-row.is-running .task-title,
.task-row.is-waiting_confirmation .task-title {
  color: var(--color-info);
}
.task-row.is-completed .task-title {
  color: var(--color-success);
}
.task-row.is-failed .task-title {
  color: var(--color-error);
}
.task-status {
  flex: none;
  padding: 3px 7px;
  border-radius: 4px;
  background: var(--color-surface-soft);
  color: var(--color-text-muted);
  font-size: 10px;
}
.task-status.running,
.task-status.waiting_confirmation {
  background: var(--color-info-soft);
  color: var(--color-info);
}
.task-status.completed {
  background: var(--color-success-soft);
  color: var(--color-success);
}
.task-status.failed {
  background: var(--color-error-soft);
  color: var(--color-error);
}
.task-prompt {
  margin: 10px 0 7px;
  color: var(--color-text-muted);
  font-size: 12px;
  line-height: 1.55;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.task-meta {
  gap: 9px;
  color: var(--color-text-faint);
  font-size: 10px;
}
.task-meta code {
  font-family: var(--font-mono);
}
.task-activity {
  margin: 9px 0 0;
  color: var(--color-text-muted);
  font-size: 11px;
}
.task-result {
  max-height: 260px;
  margin: 12px 0 0;
  overflow: auto;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  background: var(--color-surface-soft);
  color: var(--color-text);
  font: 12px/1.65 var(--font-sans);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.task-failure {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin: 11px 0 0;
  padding: 10px;
  border-radius: 5px;
  background: var(--color-error-soft);
  color: var(--color-error);
  font-size: 12px;
}
.task-failure code {
  color: inherit;
  font-size: 10px;
}
.task-confirmation {
  margin-top: 12px;
  padding: 11px;
  border: 1px solid rgba(154, 101, 10, 0.24);
  border-radius: 6px;
  background: var(--color-warning-soft);
  color: var(--color-warning);
}
.task-confirmation > div {
  gap: 7px;
}
.task-confirmation code {
  font-size: 10px;
}
.task-confirmation p {
  margin: 8px 0 4px;
  color: var(--color-text);
  font-size: 12px;
}
.task-confirmation small {
  color: var(--color-text-muted);
  overflow-wrap: anywhere;
}
.task-confirmation footer,
.task-actions {
  justify-content: flex-end;
  gap: 7px;
  margin-top: 10px;
}
.task-confirmation button,
.task-actions button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 10px;
  border-radius: 5px;
  font-size: 11px;
}
.task-confirmation .allow {
  background: var(--color-success-soft);
  color: var(--color-success);
}
.task-confirmation .deny,
.task-actions button {
  background: var(--color-error-soft);
  color: var(--color-error);
}
.spinning {
  animation: task-spin 0.8s linear infinite;
}
@keyframes task-spin {
  to {
    transform: rotate(360deg);
  }
}
@media (max-width: 720px) {
  .task-create {
    grid-template-columns: 1fr;
  }
  .task-submit {
    justify-self: end;
  }
}
</style>
