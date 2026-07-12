<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Eye, EyeOff, FolderOpen, Settings2, X } from "lucide-vue-next";
import { normalizeServerAddress } from "../../services/runtimeConfig";
import { useSettingsStore } from "../../stores/settings";

const settings = useSettingsStore();
const open = ref(false);
const revealToken = ref(false);
const saved = ref(false);
const adminUrl = computed(() => {
  try {
    return `${normalizeServerAddress(settings.values.serverAddress).baseUrl}/admin`;
  } catch {
    return "#";
  }
});

async function show(): Promise<void> {
  open.value = true;
  saved.value = false;
  await settings.loadWorkspace();
}
function close(): void {
  open.value = false;
}
async function save(): Promise<void> {
  try {
    await settings.save();
    saved.value = true;
    window.dispatchEvent(new Event("echo-settings-saved"));
    window.setTimeout(close, 500);
  } catch {
    saved.value = false;
  }
}
function onKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") close();
}
onMounted(() => {
  window.addEventListener("echo-open-settings", show);
  window.addEventListener("keydown", onKeydown);
});
onBeforeUnmount(() => {
  window.removeEventListener("echo-open-settings", show);
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div v-if="open" class="dialog-backdrop no-drag" @mousedown.self="close">
        <section
          class="settings-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="settings-title"
        >
          <header>
            <div class="dialog-title">
              <span><Settings2 :size="19" /></span>
              <div>
                <h2 id="settings-title">设置</h2>
                <p>连接、本地工具和 Echo 的运行偏好</p>
              </div>
            </div>
            <button
              class="dialog-close"
              title="关闭"
              aria-label="关闭设置"
              @click="close"
            >
              <X :size="18" />
            </button>
          </header>
          <div class="settings-content">
            <section class="settings-group">
              <div class="settings-group-heading">
                <strong>连接</strong><span>后端服务与访问凭据</span>
              </div>
              <label
                ><span>后端地址</span
                ><input
                  v-model="settings.values.serverAddress"
                  type="text"
                  placeholder="127.0.0.1:18000"
              /></label>
              <label
                ><span>Access Token</span>
                <div class="field-with-action">
                  <input
                    v-model="settings.values.accessToken"
                    :type="revealToken ? 'text' : 'password'"
                    placeholder="可选"
                  /><button
                    type="button"
                    :title="revealToken ? '隐藏令牌' : '显示令牌'"
                    @click="revealToken = !revealToken"
                  >
                    <EyeOff v-if="revealToken" :size="17" /><Eye
                      v-else
                      :size="17"
                    />
                  </button></div
              ></label>
            </section>
            <section class="settings-group">
              <div class="settings-group-heading">
                <strong>本地工具</strong><span>文件工具只能访问该目录</span>
              </div>
              <label
                ><span>工作目录</span>
                <div class="field-with-action">
                  <input
                    v-model="settings.values.workspaceRoot"
                    type="text"
                    placeholder="选择本地工作目录"
                  /><button
                    type="button"
                    title="选择目录"
                    @click="settings.chooseWorkspace"
                  >
                    <FolderOpen :size="17" />
                  </button></div
              ></label>
            </section>
            <section class="settings-group compact-group">
              <div class="settings-group-heading">
                <strong>观察模式</strong><span>屏幕变化分析的场景提示</span>
              </div>
              <select v-model="settings.values.observerMode">
                <option value="general">通用</option>
                <option value="terraria">泰拉瑞亚</option>
              </select>
            </section>
            <a
              class="admin-link"
              :href="adminUrl"
              target="_blank"
              rel="noopener noreferrer"
              >打开模型管理页面</a
            >
            <p v-if="settings.error" class="settings-feedback error">
              {{ settings.error }}
            </p>
            <p v-else-if="saved" class="settings-feedback success">
              设置已保存
            </p>
          </div>
          <footer>
            <button class="secondary-button" @click="close">取消</button
            ><button
              class="primary-button"
              :disabled="settings.loading"
              @click="save"
            >
              {{ settings.loading ? "保存中…" : "保存设置" }}
            </button>
          </footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>
