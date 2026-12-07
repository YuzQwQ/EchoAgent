<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { desktop, type CaptureSource } from "../../services/electronBridge";
import { normalizeServerAddress } from "../../services/runtimeConfig";
import type { ObserverRoute } from "../../services/screenObserver";
import { useRuntimeStore } from "../../stores/runtime";
import { useSettingsStore } from "../../stores/settings";
import type { ObservationNotice } from "../../types/messages";

const props = defineProps<{
  observationNotice?: ObservationNotice | null;
  observationInvalidation?: { message: string } | null;
}>();
const emit = defineEmits<{ dismissObservationNotice: [] }>();

const runtime = useRuntimeStore();
const settings = useSettingsStore();
const open = ref(false);
const dialog = ref<HTMLElement | null>(null);
const sources = ref<CaptureSource[]>([]);
const selected = ref("");
const selectedInstanceId = ref<string>();
const refreshing = ref(false);
const starting = ref(false);
const changingPermission = ref(false);
const listError = ref("");
const selectionError = ref("");
const observerRoute = ref<ObserverRoute | null>(null);
const checkingDestination = ref(false);
const destinationError = ref("");
const refreshIntervalMs = 5_000;
const statusLabels = {
  foreground: "前台",
  background: "后台",
  minimized: "已最小化",
  unavailable: "不可观察",
  unknown: "状态未知",
};
const permissionLabels = {
  unapproved: "未授权",
  allowed: "本次允许",
  blocked: "已禁止",
};
let generation = 0;
let destinationGeneration = 0;
let refreshTimer: number | undefined;
let pendingList: Promise<CaptureSource[]> | undefined;
let previousFocus: HTMLElement | null = null;

const selectedSource = computed(() =>
  sources.value.find(
    (source) =>
      source.id === selected.value &&
      !!source.instanceId &&
      source.instanceId === selectedInstanceId.value,
  ),
);

const readyRoute = computed(() => {
  const route = observerRoute.value;
  return route?.available &&
    runtime.connected &&
    route.backendOrigin === backendAddress.value
    ? route
    : null;
});

const canStart = computed(() => {
  const source = selectedSource.value;
  return (
    !!source &&
    source.permission !== "blocked" &&
    source.status !== "minimized" &&
    source.status !== "unavailable" &&
    !!readyRoute.value &&
    !changingPermission.value &&
    !starting.value
  );
});

const backendAddress = computed(() => {
  try {
    return normalizeServerAddress(settings.values.serverAddress).baseUrl;
  } catch {
    return "地址不可用";
  }
});
const backendLabel =
  new window.URLSearchParams(window.location.search).get("mode") === "bridge"
    ? "配置的 Bridge 后端"
    : "配置的后端";

const options = computed(() => {
  const windowsByName = new Map<string, CaptureSource[]>();
  for (const source of sources.value) {
    const matching = windowsByName.get(source.name) ?? [];
    matching.push(source);
    windowsByName.set(source.name, matching);
  }
  return sources.value.map((source) => {
    const sameName = windowsByName.get(source.name) ?? [];
    const parts = [`窗口：${source.name}`];
    if (sameName.length > 1) {
      if (source.appName) parts.push(source.appName);
      const sameApp = sameName
        .filter((other) => other.appName === source.appName)
        .sort((left, right) => left.id.localeCompare(right.id));
      if (sameApp.length > 1)
        parts.push(
          `#${sameApp.findIndex((other) => other.id === source.id) + 1}`,
        );
    }
    parts.push(
      statusLabels[source.status ?? "unknown"],
      permissionLabels[source.permission ?? "unapproved"],
    );
    return { source, label: parts.join(" · ") };
  });
});

const selectedLabel = computed(
  () =>
    options.value.find(({ source }) => source === selectedSource.value)?.label,
);

function clearRefreshTimer(): void {
  window.clearTimeout(refreshTimer);
  refreshTimer = undefined;
}

function scheduleRefresh(): void {
  clearRefreshTimer();
  if (
    open.value &&
    !starting.value &&
    !changingPermission.value &&
    !refreshing.value
  )
    refreshTimer = window.setTimeout(() => void refresh(), refreshIntervalMs);
}

function show(): void {
  if (open.value) return;
  previousFocus =
    document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
  generation += 1;
  open.value = true;
  selected.value = "";
  selectedInstanceId.value = undefined;
  sources.value = [];
  listError.value = "";
  selectionError.value = "";
  void nextTick(() => dialog.value?.focus());
  void refresh();
  void checkDestination();
}

function clearDestination(message = ""): void {
  destinationGeneration += 1;
  observerRoute.value = null;
  checkingDestination.value = false;
  destinationError.value = message;
}

async function checkDestination(): Promise<void> {
  clearDestination();
  if (!runtime.connected) {
    destinationError.value = "请先连接后端，再确认观察画面的接收方。";
    return;
  }
  const current = destinationGeneration;
  checkingDestination.value = true;
  try {
    const route = await window.echoRuntime.observer.getCapabilities();
    if (current !== destinationGeneration || !open.value) return;
    observerRoute.value = route;
    if (!route.available)
      destinationError.value = "后端未提供可用的视觉服务，观察暂不可用。";
    else if (route.backendOrigin !== backendAddress.value)
      destinationError.value = "请连接当前配置的后端，再确认视觉服务。";
  } catch (cause) {
    if (current === destinationGeneration && open.value)
      destinationError.value =
        cause instanceof Error ? cause.message : "无法确认观察画面的接收方。";
  } finally {
    if (current === destinationGeneration) checkingDestination.value = false;
  }
}

watch(
  () => runtime.connected,
  () => {
    if (open.value) void checkDestination();
  },
);
watch(
  () => props.observationInvalidation,
  (invalidation) => {
    if (invalidation) clearDestination(invalidation.message);
  },
);

async function refresh(): Promise<void> {
  if (
    !open.value ||
    starting.value ||
    changingPermission.value ||
    refreshing.value
  )
    return;
  clearRefreshTimer();
  refreshing.value = true;
  const current = generation;
  let request: Promise<CaptureSource[]> | undefined;
  try {
    // A previously closed panel can still have one enumeration in progress.
    if (pendingList) await pendingList.catch(() => {});
    if (current !== generation || starting.value || changingPermission.value)
      return;
    request = desktop.listCaptureSources();
    pendingList = request;
    const result = await request;
    if (current !== generation || starting.value || changingPermission.value)
      return;
    sources.value = result.filter((source) => source.kind === "window");
    listError.value = "";
    if (selected.value && !selectedSource.value) {
      const replacement = sources.value.some(
        (source) => source.id === selected.value,
      );
      selected.value = "";
      selectedInstanceId.value = undefined;
      selectionError.value = replacement
        ? "所选窗口实例已变更，请重新选择。"
        : "所选来源已不可用，请重新选择。";
    }
  } catch {
    if (current === generation && !starting.value && !changingPermission.value)
      listError.value = "无法读取来源，请重试。";
  } finally {
    if (pendingList === request) pendingList = undefined;
    if (current === generation) {
      refreshing.value = false;
      scheduleRefresh();
    }
  }
}

function chooseSource(event: Event): void {
  if (!(event.target instanceof window.HTMLSelectElement)) return;
  const id = event.target.value;
  const source = sources.value.find((item) => item.id === id);
  selectedInstanceId.value = source?.instanceId;
  selectionError.value = "";
}

async function togglePermission(): Promise<void> {
  const source = selectedSource.value;
  if (
    !source?.instanceId ||
    !open.value ||
    starting.value ||
    changingPermission.value
  )
    return;
  const current = generation;
  const blocked = source.permission !== "blocked";
  clearRefreshTimer();
  changingPermission.value = true;
  selectionError.value = "";
  try {
    const updated = await desktop.setCaptureSourceBlocked(
      source.id,
      source.instanceId,
      blocked,
    );
    if (current !== generation) return;
    if (updated) {
      // A successful unblock removes the denial; the next start still requires a click.
      source.permission = blocked ? "blocked" : "unapproved";
    } else {
      selectionError.value = "无法更新观察权限，请刷新后重试。";
    }
  } catch {
    if (current === generation)
      selectionError.value = "无法更新观察权限，请刷新后重试。";
  } finally {
    // Prevent a previously started inventory call from restoring the old permission.
    if (pendingList) await pendingList.catch(() => {});
    changingPermission.value = false;
    void refresh();
  }
}

function dismiss(): void {
  generation += 1;
  clearDestination();
  clearRefreshTimer();
  open.value = false;
  refreshing.value = false;
  starting.value = false;
  const focusTarget = previousFocus;
  previousFocus = null;
  void nextTick(() => {
    if (!open.value && focusTarget?.isConnected) focusTarget.focus();
  });
}

function close(): void {
  const cancelStart = starting.value;
  dismiss();
  if (cancelStart) stop();
}

function stop(): void {
  window.echoRuntime.observer.stop();
}

async function start(): Promise<void> {
  const source = selectedSource.value;
  const route = readyRoute.value;
  if (!source || !route || !open.value || !canStart.value) return;
  const current = generation;
  clearRefreshTimer();
  starting.value = true;
  selectionError.value = "";
  try {
    await window.echoRuntime.observer.start(source, route.revision);
    if (current !== generation) return;
    if (runtime.observerActive) dismiss();
    else if (!destinationError.value)
      selectionError.value = "观察未开始，请重试。";
  } catch (cause) {
    if (current === generation)
      selectionError.value =
        cause instanceof Error ? cause.message : "无法开始观察";
  } finally {
    if (current === generation) {
      starting.value = false;
      scheduleRefresh();
    }
  }
}

function keydown(event: KeyboardEvent): void {
  if (event.key === "Escape" && open.value) {
    event.preventDefault();
    close();
  }
}
onMounted(() => {
  window.addEventListener("echo-select-capture-source", show);
  window.addEventListener("keydown", keydown);
});
onBeforeUnmount(() => {
  generation += 1;
  clearDestination();
  clearRefreshTimer();
  window.removeEventListener("echo-select-capture-source", show);
  window.removeEventListener("keydown", keydown);
});
</script>

<template>
  <aside
    v-if="runtime.observerActive"
    class="capture-indicator no-drag"
    aria-live="polite"
  >
    <div class="capture-indicator-copy">
      <span :title="runtime.observerSource"
        >观察中 · {{ runtime.observerSource }}</span
      >
      <span
        v-if="observationNotice"
        :class="
          observationNotice.type === 'result'
            ? 'capture-observation-result'
            : 'capture-error'
        "
        :title="observationNotice.content"
        >{{ observationNotice.content }}</span
      >
    </div>
    <button @click="show">更换来源</button>
    <button @click="stop">停止观察</button>
  </aside>
  <aside
    v-else-if="observationNotice?.type === 'error'"
    class="capture-terminal-notice no-drag"
    role="status"
  >
    <span>{{ observationNotice.content }}</span>
    <button @click="emit('dismissObservationNotice')">关闭提示</button>
  </aside>
  <Teleport to="body">
    <div v-if="open" class="dialog-backdrop no-drag" @mousedown.self="close">
      <section
        ref="dialog"
        class="capture-dialog"
        role="dialog"
        tabindex="-1"
        aria-modal="true"
        aria-labelledby="capture-title"
        aria-describedby="capture-description"
      >
        <h2 id="capture-title">窗口观察</h2>
        <p id="capture-description">
          观察范围是整个所选窗口。若选择浏览器窗口，观察会随该窗口显示的标签页变化。观察不会授予键鼠控制权限。
        </p>
        <p class="capture-active-source" aria-live="polite">
          <template v-if="starting">正在准备观察…</template>
          <template v-else-if="runtime.observerActive">
            当前观察 · {{ runtime.observerSource }}
          </template>
          <template v-else>观察已停止</template>
        </p>
        <label for="capture-source">选择窗口</label>
        <select
          id="capture-source"
          v-model="selected"
          :disabled="!sources.length || starting || changingPermission"
          @change="chooseSource"
        >
          <option value="" disabled>请选择来源</option>
          <option
            v-for="{ source, label } in options"
            :key="source.id"
            :value="source.id"
            :disabled="!source.instanceId"
          >
            {{ label }}
          </option>
        </select>
        <p v-if="refreshing && !sources.length" role="status">
          正在读取可用来源…
        </p>
        <p v-else-if="listError" class="capture-error" role="alert">
          {{ listError }}
        </p>
        <p v-else-if="!sources.length" role="status">
          没有可用窗口，请检查系统录屏权限或打开目标窗口。
        </p>
        <dl v-if="selectedSource" class="capture-scope">
          <dt>所选窗口</dt>
          <dd>{{ selectedLabel }}</dd>
          <dt>{{ backendLabel }}</dt>
          <dd>{{ readyRoute?.backendOrigin ?? backendAddress }}</dd>
          <dt>视觉服务</dt>
          <dd id="capture-vision-destination">
            {{ readyRoute?.destination ?? "尚未确认" }}
          </dd>
        </dl>
        <p
          v-if="
            selectedSource &&
            selectedSource.permission !== 'blocked' &&
            readyRoute
          "
        >
          开始后，本次选定窗口的变化画面将发送给已确认的后端和视觉服务。
        </p>
        <p
          v-if="checkingDestination || destinationError"
          id="capture-capability-status"
          role="status"
        >
          {{
            checkingDestination ? "正在确认后端和视觉服务…" : destinationError
          }}
        </p>
        <p v-if="selectionError" class="capture-error" role="alert">
          {{ selectionError }}
        </p>
        <footer>
          <button
            v-if="selectedSource"
            id="capture-permission-toggle"
            :disabled="starting || changingPermission"
            @click="togglePermission"
          >
            {{
              selectedSource.permission === "blocked" ? "解除禁止" : "禁止观察"
            }}
          </button>
          <button
            :disabled="starting || changingPermission || refreshing"
            @click="refresh"
          >
            刷新
          </button>
          <button
            v-if="destinationError && runtime.connected"
            :disabled="starting"
            @click="checkDestination"
          >
            重试连接
          </button>
          <button @click="close">取消</button>
          <button :disabled="!canStart" @click="start">
            {{ starting ? "正在开始…" : "开始观察" }}
          </button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.capture-dialog {
  width: min(460px, calc(100vw - 24px));
  max-height: calc(100vh - 24px);
  overflow-y: auto;
  padding: 24px;
  border: 1px solid var(--border-subtle, #454852);
  border-radius: 16px;
  background: var(--surface-panel, #20232b);
  color: var(--text-primary, #f0f0f2);
  box-shadow: 0 20px 80px #0006;
}
.capture-dialog h2 {
  margin: 0 0 12px;
  font-size: 19px;
}
.capture-dialog p {
  font-size: 13px;
  line-height: 1.6;
  margin: 12px 0;
}
.capture-dialog label {
  display: block;
  margin: 18px 0 8px;
}
.capture-dialog select {
  width: 100%;
  padding: 10px;
  color: inherit;
  background: #171a22;
  border: 1px solid #565967;
  border-radius: 8px;
}
.capture-dialog footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 20px;
}
.capture-dialog button,
.capture-indicator button,
.capture-terminal-notice button {
  color: inherit;
  border: 1px solid #626779;
  border-radius: 6px;
  background: #303744;
  padding: 6px 10px;
  cursor: pointer;
}
.capture-dialog button:disabled {
  opacity: 0.45;
  cursor: default;
}
.capture-error {
  color: #ffb3ad;
}
.capture-active-source {
  overflow-wrap: anywhere;
  color: var(--text-secondary, #c0c4d0);
}
.capture-scope {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 5px 12px;
  margin: 14px 0 0;
  font-size: 13px;
  line-height: 1.55;
}
.capture-scope dt {
  color: var(--text-secondary, #c0c4d0);
}
.capture-scope dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.capture-indicator,
.capture-terminal-notice {
  position: absolute;
  z-index: 30;
  top: 44px;
  left: 10px;
  right: 10px;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px;
  border: 1px solid #6ba89a;
  border-radius: 10px;
  color: #e6fff7;
  background: #16382ff0;
  font-size: 11px;
}
.capture-terminal-notice {
  background: #3b252b;
  border-color: #a56872;
}
.capture-indicator-copy,
.capture-terminal-notice span {
  min-width: 0;
  flex: 1;
}
.capture-indicator-copy span {
  display: block;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.capture-indicator button,
.capture-terminal-notice button {
  flex-shrink: 0;
  padding: 4px 6px;
  font-size: 11px;
}
</style>
