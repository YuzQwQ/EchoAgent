<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from "vue";
import { Ban, Check, Clock3, ShieldAlert } from "lucide-vue-next";
import { useConfirmationStore } from "../../stores/confirmation";

const emit = defineEmits<{ resolve: [approved: boolean] }>();
const confirmation = useConfirmationStore();
const accessLabel = computed(() => {
  const labels: Record<string, string> = {
    read: "读取",
    write: "写入",
    external: "外部服务",
    control: "系统控制",
  };
  return (confirmation.pending?.access || [])
    .map((item) => labels[item] || item)
    .join(" · ");
});
const confidenceLabel = computed(() => {
  const value = confirmation.pending?.confidence;
  return typeof value === "number" ? `${Math.round(value * 100)}%` : "";
});

function formatAction(action: {
  type: string;
  x?: number;
  y?: number;
  button?: string;
  clicks?: number;
  scrollDelta?: number;
  key?: string;
  durationMs?: number;
}): string {
  const parts = [action.type];
  if (typeof action.x === "number" && typeof action.y === "number") {
    parts.push(`(${action.x.toFixed(3)}, ${action.y.toFixed(3)})`);
  }
  if (action.button) parts.push(action.button);
  if (typeof action.clicks === "number") parts.push(`x${action.clicks}`);
  if (typeof action.scrollDelta === "number") {
    parts.push(`scroll ${action.scrollDelta}`);
  }
  if (action.key) parts.push(action.key);
  if (typeof action.durationMs === "number")
    parts.push(`${action.durationMs}ms`);
  return parts.join(" · ");
}

function resolve(approved: boolean): void {
  if (!confirmation.resolving) emit("resolve", approved);
}
function onKeydown(event: KeyboardEvent): void {
  if (
    event.key === "Escape" &&
    confirmation.visible &&
    !confirmation.resolving
  ) {
    event.preventDefault();
    resolve(false);
  }
}
onMounted(() => window.addEventListener("keydown", onKeydown));
onBeforeUnmount(() => window.removeEventListener("keydown", onKeydown));
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div
        v-if="confirmation.pending"
        class="dialog-backdrop confirmation-backdrop no-drag"
      >
        <section
          class="confirmation-dialog"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="confirmation-title"
          aria-describedby="confirmation-description"
        >
          <header>
            <span class="confirmation-icon"><ShieldAlert :size="22" /></span>
            <div>
              <p>执行前确认</p>
              <h2 id="confirmation-title">Echo 想使用受保护工具</h2>
            </div>
          </header>

          <div class="confirmation-content">
            <div class="confirmation-tool-row">
              <code>{{ confirmation.pending.tool }}</code>
              <span>{{ accessLabel }}</span>
            </div>
            <p id="confirmation-description">
              {{ confirmation.pending.message }}。只有本次调用会获得授权。
            </p>
            <dl v-if="confirmation.pending.target" class="confirmation-target">
              <dt>目标</dt>
              <dd>{{ confirmation.pending.target }}</dd>
            </dl>
            <section
              v-if="confirmation.pending.actionPreview.length"
              class="confirmation-action-preview"
              aria-label="本次冻结动作"
            >
              <div>
                <strong>本次冻结动作</strong>
                <span v-if="confidenceLabel">置信度 {{ confidenceLabel }}</span>
              </div>
              <code
                v-for="(action, index) in confirmation.pending.actionPreview"
                :key="`${action.type}-${index}`"
                >{{ formatAction(action) }}</code
              >
              <p v-if="confirmation.pending.expectedChange">
                预期变化：{{ confirmation.pending.expectedChange }}
              </p>
            </section>
            <p class="confirmation-expiry">
              <Clock3
                :size="15"
              />此请求会自动失效，完整内容不会显示在确认窗口中。
            </p>
            <p v-if="confirmation.error" class="confirmation-error">
              {{ confirmation.error }}
            </p>
          </div>

          <footer>
            <button
              class="secondary-button confirmation-deny"
              type="button"
              :disabled="confirmation.resolving"
              @click="resolve(false)"
            >
              <Ban :size="17" />拒绝
            </button>
            <button
              class="primary-button confirmation-allow"
              type="button"
              :disabled="confirmation.resolving"
              @click="resolve(true)"
            >
              <Check :size="17" />{{
                confirmation.resolving ? "处理中…" : "允许一次"
              }}
            </button>
          </footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>
