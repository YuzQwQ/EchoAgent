<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { desktop, type CaptureSource } from "../../services/electronBridge";
import { useRuntimeStore } from "../../stores/runtime";

const runtime = useRuntimeStore();
const open = ref(false);
const sources = ref<CaptureSource[]>([]);
const selected = ref("");
const loading = ref(false);
const starting = ref(false);
const error = ref("");
let generation = 0;

async function show(): Promise<void> {
  window.echoRuntime.observer.stop();
  open.value = true;
  selected.value = "";
  sources.value = [];
  error.value = "";
  loading.value = true;
  const current = ++generation;
  try {
    const result = await desktop.listCaptureSources();
    if (current !== generation) return;
    sources.value = result;
    if (!result.length)
      error.value = "没有可用来源，请检查系统录屏权限或打开目标窗口。";
  } catch {
    if (current === generation) error.value = "无法读取来源，请重试。";
  } finally {
    if (current === generation) loading.value = false;
  }
}
function close(): void {
  generation += 1;
  open.value = false;
  starting.value = false;
  window.echoRuntime.observer.stop();
}
function stop(): void {
  window.echoRuntime.observer.stop();
}
async function start(): Promise<void> {
  const source = sources.value.find((item) => item.id === selected.value);
  if (!source || starting.value) return;
  const current = generation;
  starting.value = true;
  error.value = "";
  try {
    await window.echoRuntime.observer.start(source);
    if (current === generation && runtime.observerActive) open.value = false;
  } catch (cause) {
    if (current === generation)
      error.value = cause instanceof Error ? cause.message : "无法开始观察";
  } finally {
    if (current === generation) starting.value = false;
  }
}
function keydown(event: KeyboardEvent): void {
  if (event.key === "Escape" && open.value) close();
}
onMounted(() => {
  window.addEventListener("echo-select-capture-source", show);
  window.addEventListener("keydown", keydown);
});
onBeforeUnmount(() => {
  generation += 1;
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
    <span :title="runtime.observerSource"
      >观察中 · {{ runtime.observerSource }}</span
    >
    <button @click="show">更换来源</button>
    <button @click="stop">停止观察</button>
  </aside>
  <Teleport to="body">
    <div v-if="open" class="dialog-backdrop no-drag" @mousedown.self="close">
      <section
        class="capture-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="capture-title"
      >
        <h2 id="capture-title">选择观察来源</h2>
        <p>
          选定范围的画面会发送到已配置的视觉服务。观察不会授予键鼠控制权限。
        </p>
        <label for="capture-source">窗口或显示器</label>
        <select
          id="capture-source"
          v-model="selected"
          :disabled="loading || starting"
        >
          <option value="" disabled>请选择来源</option>
          <option v-for="source in sources" :key="source.id" :value="source.id">
            {{ source.kind === "window" ? "窗口" : "显示器" }}：{{
              source.name
            }}
          </option>
        </select>
        <p v-if="loading" role="status">正在读取可用来源…</p>
        <p v-if="error" class="capture-error" role="alert">{{ error }}</p>
        <footer>
          <button :disabled="starting || loading" @click="show">刷新</button>
          <button @click="close">取消</button>
          <button :disabled="!selected || starting || loading" @click="start">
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
  justify-content: flex-end;
  gap: 10px;
  margin-top: 20px;
}
.capture-dialog button,
.capture-indicator button {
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
.capture-indicator {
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
.capture-indicator span {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.capture-indicator button {
  flex-shrink: 0;
  padding: 4px 6px;
  font-size: 11px;
}
</style>
