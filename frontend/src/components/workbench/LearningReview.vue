<script setup lang="ts">
import { onMounted } from "vue";
import {
  BrainCircuit,
  Check,
  LoaderCircle,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-vue-next";
import { useLearningStore } from "../../stores/learning";
import type {
  LearningCandidate,
  LearningStatusFilter,
} from "../../types/learning";

const learning = useLearningStore();
const filters: Array<{ value: LearningStatusFilter; label: string }> = [
  { value: "pending", label: "待审核" },
  { value: "approved", label: "已批准" },
  { value: "rejected", label: "已拒绝" },
  { value: "all", label: "全部" },
];

function formatTime(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString("zh-CN", { hour12: false });
}

function statusLabel(candidate: LearningCandidate): string {
  return { pending: "待审核", approved: "已批准", rejected: "已拒绝" }[
    candidate.status
  ];
}

function isVisual(candidate: LearningCandidate): boolean {
  return candidate.kind === "skill" && candidate.skill_type === "visual";
}

function metadataList(
  candidate: LearningCandidate,
  key: "task_cues" | "rules" | "feedback_ids",
): string[] {
  const value = candidate.metadata?.[key];
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

onMounted(() => learning.reload());
</script>

<template>
  <section class="learning-review">
    <header class="learning-controls">
      <div class="learning-filters" aria-label="候选状态筛选">
        <button
          v-for="item in filters"
          :key="item.value"
          type="button"
          :class="{ active: learning.filter === item.value }"
          @click="learning.reload(item.value)"
        >
          {{ item.label }}
        </button>
      </div>
      <button
        class="learning-refresh"
        type="button"
        title="刷新候选"
        aria-label="刷新候选"
        :disabled="learning.loading"
        @click="learning.reload()"
      >
        <RefreshCw :size="16" :class="{ spinning: learning.loading }" />
      </button>
    </header>

    <div v-if="learning.workspaceRoot" class="learning-scope">
      <ShieldCheck :size="14" />
      <span>当前工作目录</span>
      <code>{{ learning.workspaceRoot }}</code>
    </div>
    <p v-if="!learning.enabled" class="learning-notice">
      治理式学习当前已关闭。现有候选仍可审核，但不会进入 Echo 上下文。
    </p>
    <p v-else-if="!learning.visualLearningEnabled" class="learning-notice">
      视觉技能学习当前已关闭。候选仍可审核，但不会进入视觉控制会话。
    </p>
    <p v-if="learning.error" class="learning-error" role="alert">
      {{ learning.error }}
    </p>

    <div
      v-if="learning.loading && !learning.candidates.length"
      class="learning-empty"
    >
      <LoaderCircle :size="22" class="spinning" />
      <span>正在读取候选</span>
    </div>
    <div v-else-if="!learning.candidates.length" class="learning-empty">
      <BrainCircuit :size="24" />
      <strong>这里暂时没有候选</strong>
      <span>Echo 提出的长期记忆或可复用流程会出现在这里。</span>
    </div>
    <div v-else class="learning-list">
      <article
        v-for="candidate in learning.candidates"
        :key="candidate.id"
        class="learning-row"
      >
        <header>
          <div class="learning-title">
            <span
              class="learning-kind"
              :class="{ visual: isVisual(candidate) }"
              >{{
                candidate.kind === "memory"
                  ? "记忆"
                  : isVisual(candidate)
                    ? "视觉技能"
                    : "技能"
              }}</span
            >
            <strong>{{ candidate.title }}</strong>
          </div>
          <span class="learning-status" :class="candidate.status">
            {{ statusLabel(candidate) }}
          </span>
        </header>
        <dl class="learning-meta">
          <div>
            <dt>提出理由</dt>
            <dd>{{ candidate.reason }}</dd>
          </div>
          <div>
            <dt>创建时间</dt>
            <dd>{{ formatTime(candidate.created_at) }}</dd>
          </div>
          <div v-if="candidate.reviewed_at">
            <dt>审核时间</dt>
            <dd>{{ formatTime(candidate.reviewed_at) }}</dd>
          </div>
          <div v-if="candidate.review_note">
            <dt>审核备注</dt>
            <dd>{{ candidate.review_note }}</dd>
          </div>
        </dl>
        <section v-if="isVisual(candidate)" class="visual-skill-details">
          <dl>
            <div>
              <dt>目标范围</dt>
              <dd>{{ candidate.metadata?.target_scope || "未指定" }}</dd>
            </div>
            <div>
              <dt>证据</dt>
              <dd>{{ metadataList(candidate, "feedback_ids").length }} 条</dd>
            </div>
            <div v-if="candidate.metadata?.supersedes">
              <dt>替代版本</dt>
              <dd>
                <code>{{ candidate.metadata.supersedes }}</code>
              </dd>
            </div>
          </dl>
          <div class="visual-skill-block">
            <strong>任务线索</strong>
            <div class="visual-skill-cues">
              <span
                v-for="cue in metadataList(candidate, 'task_cues')"
                :key="cue"
                >{{ cue }}</span
              >
            </div>
          </div>
          <div class="visual-skill-block">
            <strong>识别规则</strong>
            <ol>
              <li v-for="rule in metadataList(candidate, 'rules')" :key="rule">
                {{ rule }}
              </li>
            </ol>
          </div>
          <details class="visual-skill-evidence">
            <summary>查看证据引用</summary>
            <code
              v-for="feedbackId in metadataList(candidate, 'feedback_ids')"
              :key="feedbackId"
              >{{ feedbackId }}</code
            >
          </details>
        </section>
        <pre v-else class="learning-content">{{ candidate.content }}</pre>
        <footer v-if="candidate.status === 'pending'">
          <button
            class="approve"
            type="button"
            title="批准候选"
            :disabled="Boolean(learning.reviewingId)"
            @click="learning.review(candidate.id, 'approve')"
          >
            <Check :size="16" /><span>批准</span>
          </button>
          <button
            class="reject"
            type="button"
            title="拒绝候选"
            :disabled="Boolean(learning.reviewingId)"
            @click="learning.review(candidate.id, 'reject')"
          >
            <X :size="16" /><span>拒绝</span>
          </button>
        </footer>
      </article>
    </div>
  </section>
</template>

<style scoped>
.learning-review {
  min-height: 0;
  overflow-y: auto;
  background: var(--color-surface);
}
.learning-controls {
  position: sticky;
  z-index: 2;
  top: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--color-border);
  background: rgba(255, 255, 255, 0.96);
  backdrop-filter: blur(10px);
}
.learning-filters {
  display: inline-flex;
  padding: 2px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  background: var(--color-surface-soft);
}
.learning-filters button,
.learning-refresh,
.learning-row footer button {
  border: 0;
  cursor: pointer;
}
.learning-filters button {
  height: 28px;
  padding: 0 10px;
  border-radius: 4px;
  background: transparent;
  color: var(--color-text-muted);
  font-size: 12px;
}
.learning-filters button.active {
  background: var(--color-surface);
  color: var(--color-text);
  box-shadow: 0 1px 3px rgba(25, 30, 34, 0.1);
}
.learning-refresh {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 5px;
  background: transparent;
  color: var(--color-text-muted);
}
.learning-refresh:hover {
  background: var(--color-surface-soft);
  color: var(--color-text);
}
.learning-refresh:disabled {
  cursor: default;
  opacity: 0.45;
}
.learning-scope,
.learning-notice,
.learning-error {
  width: min(820px, calc(100% - 40px));
  margin: 14px auto 0;
}
.learning-scope {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--color-text-muted);
  font-size: 11px;
}
.learning-scope code {
  min-width: 0;
  overflow: hidden;
  color: var(--color-text);
  font-family: var(--font-mono);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.learning-notice,
.learning-error {
  padding: 9px 11px;
  border-radius: 5px;
  font-size: 12px;
}
.learning-notice {
  background: var(--color-warning-soft);
  color: var(--color-warning);
}
.learning-error {
  background: var(--color-error-soft);
  color: var(--color-error);
}
.learning-empty {
  min-height: 280px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 32px;
  color: var(--color-text-muted);
  text-align: center;
}
.learning-empty strong {
  color: var(--color-text);
}
.learning-list {
  width: min(820px, calc(100% - 40px));
  margin: 8px auto 32px;
}
.learning-row {
  padding: 18px 0;
  border-bottom: 1px solid var(--color-border);
}
.learning-row > header,
.learning-title,
.learning-row footer {
  display: flex;
  align-items: center;
}
.learning-row > header {
  justify-content: space-between;
  gap: 14px;
}
.learning-title {
  min-width: 0;
  gap: 9px;
}
.learning-title strong {
  overflow-wrap: anywhere;
}
.learning-kind,
.learning-status {
  flex: none;
  padding: 3px 6px;
  border-radius: 4px;
  font-size: 10px;
}
.learning-kind {
  background: var(--color-info-soft);
  color: var(--color-info);
}
.learning-kind.visual {
  background: var(--color-success-soft);
  color: var(--color-success);
}
.learning-status.pending {
  background: var(--color-warning-soft);
  color: var(--color-warning);
}
.learning-status.approved {
  background: var(--color-success-soft);
  color: var(--color-success);
}
.learning-status.rejected {
  background: var(--color-error-soft);
  color: var(--color-error);
}
.learning-meta {
  display: grid;
  gap: 6px;
  margin: 13px 0;
}
.learning-meta div {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  gap: 10px;
}
.learning-meta dt {
  color: var(--color-text-faint);
  font-size: 11px;
}
.learning-meta dd {
  margin: 0;
  color: var(--color-text-muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}
.learning-content {
  max-height: 220px;
  margin: 0;
  overflow: auto;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  background: var(--color-surface-soft);
  color: var(--color-text);
  font: 12px/1.65 var(--font-mono);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.visual-skill-details {
  display: grid;
  gap: 12px;
  padding: 13px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  background: var(--color-surface-soft);
}
.visual-skill-details dl {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
}
.visual-skill-details dl div {
  min-width: 0;
}
.visual-skill-details dt,
.visual-skill-block strong {
  color: var(--color-text-faint);
  font-size: 11px;
  font-weight: 600;
}
.visual-skill-details dd {
  margin: 4px 0 0;
  color: var(--color-text);
  font-size: 12px;
  overflow-wrap: anywhere;
}
.visual-skill-block {
  display: grid;
  gap: 7px;
}
.visual-skill-block ol {
  display: grid;
  gap: 5px;
  margin: 0;
  padding-left: 20px;
  color: var(--color-text);
  font-size: 12px;
  line-height: 1.55;
}
.visual-skill-cues {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.visual-skill-cues span {
  padding: 3px 6px;
  border: 1px solid var(--color-border);
  border-radius: 4px;
  background: var(--color-surface);
  color: var(--color-text-muted);
  font-size: 11px;
}
.visual-skill-evidence {
  color: var(--color-text-muted);
  font-size: 11px;
}
.visual-skill-evidence summary {
  cursor: pointer;
}
.visual-skill-evidence code {
  display: block;
  margin-top: 5px;
  overflow-wrap: anywhere;
}
.learning-row footer {
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}
.learning-row footer button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 10px;
  border-radius: 5px;
  font-size: 12px;
}
.learning-row footer button:disabled {
  cursor: default;
  opacity: 0.45;
}
.approve {
  background: var(--color-success-soft);
  color: var(--color-success);
}
.reject {
  background: var(--color-error-soft);
  color: var(--color-error);
}
.spinning {
  animation: learning-spin 0.8s linear infinite;
}
@keyframes learning-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
