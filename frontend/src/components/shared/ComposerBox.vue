<script setup lang="ts">
import { nextTick, ref } from "vue";
import { ImagePlus, SendHorizontal } from "lucide-vue-next";
import { useRuntimeStore } from "../../stores/runtime";
import { useSessionStore } from "../../stores/session";

const props = withDefaults(
  defineProps<{ compact?: boolean; placeholder?: string }>(),
  {
    compact: false,
    placeholder: "和 Echo 说点什么…",
  },
);
const emit = defineEmits<{ sent: [] }>();
const runtime = useRuntimeStore();
const session = useSessionStore();
const draft = ref("");
const textarea = ref<HTMLTextAreaElement | null>(null);
const imageInput = ref<HTMLInputElement | null>(null);

function resize(): void {
  if (!textarea.value) return;
  textarea.value.style.height = "auto";
  const lineHeight = 22;
  textarea.value.style.height = `${Math.min(textarea.value.scrollHeight, lineHeight * 8 + 24)}px`;
}

function submit(): void {
  if (!session.sendText(draft.value)) return;
  draft.value = "";
  void nextTick(() => {
    if (textarea.value) textarea.value.style.height = "";
    emit("sent");
  });
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submit();
  }
}

function pickImage(): void {
  imageInput.value?.click();
}
function sendImage(event: Event): void {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => session.sendImage(String(reader.result || ""));
  reader.readAsDataURL(file);
  (event.target as HTMLInputElement).value = "";
}
</script>

<template>
  <div class="composer" :class="{ compact: props.compact }">
    <button
      class="composer-tool"
      type="button"
      title="发送图片"
      aria-label="发送图片"
      :disabled="!runtime.connected"
      @click="pickImage"
    >
      <ImagePlus :size="19" />
    </button>
    <textarea
      ref="textarea"
      v-model="draft"
      rows="1"
      :placeholder="placeholder"
      :disabled="!runtime.connected"
      @input="resize"
      @keydown="onKeydown"
    />
    <button
      class="send-button"
      type="button"
      title="发送"
      aria-label="发送"
      :disabled="!draft.trim() || !runtime.connected"
      @click="submit"
    >
      <SendHorizontal :size="18" />
    </button>
    <input
      ref="imageInput"
      type="file"
      accept="image/*"
      hidden
      @change="sendImage"
    />
  </div>
</template>
