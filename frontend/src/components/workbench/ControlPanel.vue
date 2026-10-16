<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  BadgeCheck,
  Clipboard,
  Crosshair,
  Octagon,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  Square,
  Trash2,
  MessageSquareWarning,
} from "lucide-vue-next";
import { useControlStore } from "../../stores/control";

const control = useControlStore();
const form = reactive({
  windowTitle: "",
  objective: "",
  actions: ["click"] as string[],
  keys: "",
  buttons: ["left"] as string[],
  durationSeconds: 30,
  maxActions: 5,
  maxCycles: 5,
  cadenceMs: 800,
});
const actionOptions = [
  ["click", "点击"],
  ["move", "移动鼠标"],
  ["scroll", "滚动"],
  ["key_press", "按键"],
  ["key_hold", "长按"],
] as const;
const buttonOptions = [
  ["left", "左键"],
  ["right", "右键"],
  ["middle", "中键"],
] as const;
const stateLabel = computed(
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
const statusTone = computed(() => {
  const state = control.session?.state;
  if (state === "running") return "success";
  if (state === "paused" || state === "stopping") return "warning";
  if (state === "failed") return "error";
  return "neutral";
});
const usesKeyboard = computed(() =>
  form.actions.some((action) => ["key_press", "key_hold"].includes(action)),
);
const usesClick = computed(() => form.actions.includes("click"));
const selectedCycle = ref<number | null>(null);
const feedback = reactive({
  verdict: "incorrect" as "correct" | "incorrect" | "uncertain",
  label: "",
  correction: "",
});
const history = computed(() => control.session?.history || []);
const selectedEntry = computed(() =>
  history.value.find((entry) => entry.cycle === selectedCycle.value),
);

watch(
  history,
  (items) => {
    if (!items.length) {
      selectedCycle.value = null;
      return;
    }
    if (!items.some((item) => item.cycle === selectedCycle.value)) {
      selectedCycle.value = items.at(-1)?.cycle || null;
    }
  },
  { immediate: true },
);

function toggle(list: string[], value: string): void {
  const index = list.indexOf(value);
  if (index >= 0) list.splice(index, 1);
  else list.push(value);
}

function start(): void {
  control.requestStart({
    windowTitle: form.windowTitle,
    objective: form.objective,
    allowedActions: [...form.actions],
    allowedKeys: usesKeyboard.value
      ? form.keys
          .split(/[,，\s]+/)
          .map((key) => key.trim().toLowerCase())
          .filter(Boolean)
          .slice(0, 12)
      : [],
    allowedButtons: usesClick.value ? [...form.buttons] : [],
    durationSeconds: Math.round(form.durationSeconds),
    maxActions: Math.round(form.maxActions),
    maxCycles: Math.round(form.maxCycles),
    cadenceMs: Math.round(form.cadenceMs),
  });
}

async function copyActivity(): Promise<void> {
  const text = control.copyActivityText();
  if (text) await navigator.clipboard.writeText(text);
}

function formatTime(value?: string): string {
  if (!value) return "--:--:--";
  const time = new Date(value);
  return Number.isNaN(time.getTime())
    ? "--:--:--"
    : time.toLocaleTimeString("zh-CN", { hour12: false });
}

function submitFeedback(): void {
  if (selectedCycle.value === null) return;
  control.requestVisualFeedback({
    cycle: selectedCycle.value,
    verdict: feedback.verdict,
    label: feedback.label,
    correction: feedback.correction,
  });
}
</script>

<template>
  <section class="control-panel-view">
    <div class="control-panel-scroll">
      <section
        v-if="control.active && control.session"
        class="control-session-band"
      >
        <div class="control-session-heading">
          <span class="control-state-dot" :class="statusTone" />
          <div>
            <small>{{ stateLabel }}</small>
            <strong>{{ control.session.target }}</strong>
          </div>
          <div class="control-session-actions">
            <button
              type="button"
              title="刷新状态"
              aria-label="刷新控制状态"
              :disabled="!control.connected"
              @click="control.requestStatus"
            >
              <RefreshCw :size="16" />
            </button>
            <button
              v-if="control.canPause"
              type="button"
              title="暂停"
              aria-label="暂停连续控制"
              @click="control.pause"
            >
              <Pause :size="16" />
            </button>
            <button
              v-if="control.canResume"
              type="button"
              title="继续"
              aria-label="继续连续控制"
              @click="control.resume"
            >
              <Play :size="16" />
            </button>
            <button
              v-if="control.canStop"
              type="button"
              class="control-stop-button"
              title="停止"
              aria-label="停止连续控制"
              @click="control.stop"
            >
              <Square :size="15" />停止
            </button>
          </div>
        </div>
        <p>{{ control.session.objective }}</p>
        <dl class="control-session-metrics">
          <div>
            <dt>动作</dt>
            <dd>{{ control.session.actionCount }}</dd>
          </div>
          <div>
            <dt>循环</dt>
            <dd>{{ control.session.cycleCount }}</dd>
          </div>
          <div>
            <dt>剩余动作</dt>
            <dd>{{ control.session.remainingActions }}</dd>
          </div>
          <div>
            <dt>剩余循环</dt>
            <dd>{{ control.session.remainingCycles }}</dd>
          </div>
          <div>
            <dt>剩余时间</dt>
            <dd>{{ Math.ceil(control.session.expiresInSeconds) }}s</dd>
          </div>
        </dl>
        <div v-if="control.session.pauseReason" class="control-reason">
          <strong>暂停原因</strong
          ><span>{{ control.session.pauseReason }}</span>
        </div>
        <div
          v-if="control.session.lastSceneSummary"
          class="control-observation"
        >
          <strong>最近观察</strong>
          <p>{{ control.session.lastSceneSummary }}</p>
        </div>
        <div v-if="control.session.lastOutcome" class="control-observation">
          <strong>最近结果</strong>
          <p>{{ control.session.lastOutcome }}</p>
        </div>
      </section>

      <section v-else class="control-start-form">
        <header>
          <div><Crosshair :size="18" /><strong>新建连续控制</strong></div>
          <span>授权前不会产生任何输入</span>
        </header>
        <label>
          <span>目标窗口标题</span>
          <input
            v-model="form.windowTitle"
            maxlength="300"
            placeholder="例如：极简扫雷"
          />
        </label>
        <label>
          <span>本次目标</span>
          <textarea
            v-model="form.objective"
            rows="3"
            maxlength="500"
            placeholder="描述 Echo 在这个窗口中要完成的有界任务"
          />
        </label>

        <fieldset>
          <legend>允许动作</legend>
          <div class="control-choice-grid">
            <label v-for="[value, label] in actionOptions" :key="value">
              <input
                type="checkbox"
                :checked="form.actions.includes(value)"
                @change="toggle(form.actions, value)"
              />
              <span>{{ label }}</span>
            </label>
          </div>
        </fieldset>

        <label v-if="usesKeyboard">
          <span>允许按键</span>
          <input v-model="form.keys" placeholder="例如：w, a, s, d, space" />
        </label>
        <fieldset v-if="usesClick">
          <legend>允许鼠标按钮</legend>
          <div class="control-choice-grid compact">
            <label v-for="[value, label] in buttonOptions" :key="value">
              <input
                type="checkbox"
                :checked="form.buttons.includes(value)"
                @change="toggle(form.buttons, value)"
              />
              <span>{{ label }}</span>
            </label>
          </div>
        </fieldset>

        <div class="control-limit-grid">
          <label
            ><span>时长（秒）</span
            ><input
              v-model.number="form.durationSeconds"
              type="number"
              min="10"
              max="120"
          /></label>
          <label
            ><span>动作上限</span
            ><input
              v-model.number="form.maxActions"
              type="number"
              min="1"
              max="20"
          /></label>
          <label
            ><span>循环上限</span
            ><input
              v-model.number="form.maxCycles"
              type="number"
              min="1"
              max="20"
          /></label>
          <label
            ><span>间隔（毫秒）</span
            ><input
              v-model.number="form.cadenceMs"
              type="number"
              min="500"
              max="3000"
              step="100"
          /></label>
        </div>

        <p v-if="control.error" class="control-inline-error">
          {{ control.error }}
        </p>
        <button
          class="primary-button control-start-button"
          type="button"
          :disabled="!control.connected || control.mutation !== 'idle'"
          @click="start"
        >
          <ShieldCheck :size="17" />
          {{
            control.mutation === "requesting"
              ? "等待 Echo 提交授权范围"
              : "请求有界控制"
          }}
        </button>
      </section>

      <section
        v-if="control.session && history.length"
        class="control-feedback-section"
      >
        <header>
          <div>
            <MessageSquareWarning :size="17" />
            <strong>教 Echo 识别这一轮</strong>
          </div>
          <span>只记录文字证据，审核后才会生效</span>
        </header>
        <p
          v-if="!control.session.visualLearningEnabled"
          class="control-inline-error"
        >
          视觉技能学习当前未启用。请先设置
          <code>ECHO_VISUAL_SKILL_LEARNING_ENABLED=true</code> 并重启后端。
        </p>
        <template v-else>
          <div
            class="control-cycle-selector"
            role="listbox"
            aria-label="选择控制周期"
          >
            <button
              v-for="entry in history"
              :key="entry.cycle"
              type="button"
              :class="{ active: selectedCycle === entry.cycle }"
              @click="selectedCycle = entry.cycle"
            >
              <span>第 {{ entry.cycle }} 轮</span>
              <i :class="entry.success ? 'success' : 'warning'" />
            </button>
          </div>
          <article v-if="selectedEntry" class="control-cycle-summary">
            <strong>{{ selectedEntry.sceneSummary || "无场景摘要" }}</strong>
            <p>{{ selectedEntry.outcome || "无结果摘要" }}</p>
            <small v-if="selectedEntry.expectedChange"
              >预期：{{ selectedEntry.expectedChange }}</small
            >
          </article>
          <div class="control-feedback-verdict" aria-label="反馈结论">
            <button
              v-for="option in [
                ['correct', '判断正确'],
                ['incorrect', '判断错误'],
                ['uncertain', '无法确定'],
              ] as const"
              :key="option[0]"
              type="button"
              :class="{ active: feedback.verdict === option[0] }"
              @click="feedback.verdict = option[0]"
            >
              {{ option[1] }}
            </button>
          </div>
          <label>
            <span>简短标签</span>
            <input
              v-model="feedback.label"
              maxlength="80"
              placeholder="例如：把已翻开格误判为未翻开格"
            />
          </label>
          <label>
            <span>纠正说明</span>
            <textarea
              v-model="feedback.correction"
              rows="3"
              maxlength="600"
              placeholder="说明应该观察哪些可见特征，以及下一次应如何判断"
            />
          </label>
          <p
            v-if="control.feedbackMessage"
            class="control-feedback-result"
            :class="control.feedbackState"
            role="status"
          >
            <BadgeCheck v-if="control.feedbackState === 'success'" :size="15" />
            {{ control.feedbackMessage }}
            <code v-if="control.feedbackErrorType">{{
              control.feedbackErrorType
            }}</code>
          </p>
          <button
            type="button"
            class="primary-button control-feedback-submit"
            :disabled="
              control.feedbackState === 'submitting' || selectedCycle === null
            "
            @click="submitFeedback"
          >
            <MessageSquareWarning :size="16" />
            {{
              control.feedbackState === "submitting"
                ? "正在保存"
                : "提交本轮反馈"
            }}
          </button>
        </template>
      </section>

      <section class="control-activity-section">
        <header>
          <div>
            <strong>最近活动</strong><span>{{ control.activity.length }}</span>
          </div>
          <div>
            <button
              title="复制活动摘要"
              aria-label="复制控制活动摘要"
              @click="copyActivity"
            >
              <Clipboard :size="15" />
            </button>
            <button
              title="清空活动"
              aria-label="清空控制活动"
              @click="control.clearActivity"
            >
              <Trash2 :size="15" />
            </button>
          </div>
        </header>
        <div v-if="!control.activity.length" class="control-activity-empty">
          控制事件会显示在这里，不包含截图、原始提示词或私有推理。
        </div>
        <ol v-else class="control-activity-list">
          <li
            v-for="(event, index) in [...control.activity]
              .reverse()
              .slice(0, 12)"
            :key="`${event.timestamp}-${event.event}-${index}`"
          >
            <time>{{ formatTime(event.timestamp) }}</time>
            <span :class="event.level">{{
              event.event.replace(/^control_/, "")
            }}</span>
            <p>{{ event.message }}</p>
          </li>
        </ol>
      </section>

      <button
        v-if="control.active"
        class="control-emergency-button"
        type="button"
        :disabled="!control.connected"
        @click="control.emergencyStop"
      >
        <Octagon :size="17" />立即撤销授权并停止输入
      </button>
    </div>
  </section>
</template>
