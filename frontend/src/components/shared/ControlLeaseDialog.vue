<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import {
  Ban,
  Check,
  Clock3,
  Crosshair,
  Keyboard,
  MousePointer2,
  Octagon,
  ShieldCheck,
} from "lucide-vue-next";
import { useControlStore } from "../../stores/control";

const control = useControlStore();
const denyButton = ref<InstanceType<
  typeof globalThis.HTMLButtonElement
> | null>(null);
const expiresLabel = computed(() => {
  const value = control.pendingLease?.expiresAt;
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "短时间内自动失效"
    : `${date.toLocaleTimeString("zh-CN", { hour12: false })} 失效`;
});
const resolving = computed(() =>
  ["approving", "denying"].includes(control.mutation),
);

function resolve(approved: boolean): void {
  if (!resolving.value) control.resolveLease(approved);
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== "Escape" || !control.pendingLease || resolving.value)
    return;
  event.preventDefault();
  resolve(false);
}

watch(
  () => control.pendingLease?.confirmationId,
  async (id) => {
    if (!id) return;
    await nextTick();
    denyButton.value?.focus();
  },
);

onMounted(() => window.addEventListener("keydown", onKeydown));
onBeforeUnmount(() => window.removeEventListener("keydown", onKeydown));
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div
        v-if="control.pendingLease"
        class="dialog-backdrop confirmation-backdrop control-lease-backdrop no-drag"
      >
        <section
          class="confirmation-dialog control-lease-dialog"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="control-lease-title"
          aria-describedby="control-lease-description"
        >
          <header>
            <span class="confirmation-icon control-lease-icon">
              <ShieldCheck :size="22" />
            </span>
            <div>
              <p>连续控制授权</p>
              <h2 id="control-lease-title">允许 Echo 操作这个窗口？</h2>
            </div>
          </header>

          <div class="confirmation-content control-lease-content">
            <p id="control-lease-description">
              {{ control.pendingLease.message }}
              授权只在本次连接和以下精确范围内有效，不会自动续期。
            </p>

            <dl class="confirmation-target control-lease-target">
              <dt>窗口</dt>
              <dd>{{ control.pendingLease.target }}</dd>
            </dl>

            <div class="lease-scope-grid">
              <section>
                <header><Crosshair :size="15" />允许动作</header>
                <div class="lease-chip-list">
                  <code
                    v-for="action in control.pendingLease.allowedActions"
                    :key="action"
                    >{{ action }}</code
                  >
                </div>
              </section>
              <section>
                <header><Keyboard :size="15" />允许按键</header>
                <div class="lease-chip-list">
                  <code
                    v-for="key in control.pendingLease.allowedKeys"
                    :key="key"
                    >{{ key }}</code
                  >
                  <span v-if="!control.pendingLease.allowedKeys.length"
                    >无</span
                  >
                </div>
              </section>
              <section>
                <header><MousePointer2 :size="15" />鼠标按钮</header>
                <div class="lease-chip-list">
                  <code
                    v-for="button in control.pendingLease.allowedButtons"
                    :key="button"
                    >{{ button }}</code
                  >
                  <span v-if="!control.pendingLease.allowedButtons.length"
                    >无</span
                  >
                </div>
              </section>
            </div>

            <dl class="lease-limits">
              <div>
                <dt>有效时间</dt>
                <dd>{{ control.pendingLease.durationSeconds }} 秒</dd>
              </div>
              <div>
                <dt>动作上限</dt>
                <dd>{{ control.pendingLease.maxActions }}</dd>
              </div>
              <div>
                <dt>循环上限</dt>
                <dd>{{ control.pendingLease.maxCycles }}</dd>
              </div>
              <div>
                <dt>循环间隔</dt>
                <dd>{{ control.pendingLease.cadenceMs }} ms</dd>
              </div>
            </dl>

            <p class="lease-emergency-copy">
              <Octagon :size="16" />{{ control.pendingLease.emergencyStop }}
            </p>
            <p class="confirmation-expiry">
              <Clock3 :size="15" />{{ expiresLabel }}。按 Escape 可直接拒绝。
            </p>
            <p v-if="control.error" class="confirmation-error">
              {{ control.error }}
            </p>
          </div>

          <footer>
            <button
              ref="denyButton"
              class="secondary-button confirmation-deny"
              type="button"
              :disabled="resolving"
              @click="resolve(false)"
            >
              <Ban :size="17" />拒绝
            </button>
            <button
              class="primary-button confirmation-allow"
              type="button"
              :disabled="resolving"
              @click="resolve(true)"
            >
              <Check :size="17" />{{ resolving ? "处理中" : "允许本次控制" }}
            </button>
          </footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>
