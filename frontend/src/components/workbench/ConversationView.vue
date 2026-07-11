<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from "vue";
import { MessageCircleMore } from "lucide-vue-next";
import { useSessionStore } from "../../stores/session";
import MessageItem from "./MessageItem.vue";

const session = useSessionStore();
const scroller = ref<HTMLDivElement | null>(null);
let pinnedToBottom = true;

function onScroll(): void {
  if (!scroller.value) return;
  pinnedToBottom =
    scroller.value.scrollHeight -
      scroller.value.scrollTop -
      scroller.value.clientHeight <
    80;
}
watch(
  () =>
    session.messages
      .map((message) => `${message.id}:${message.content.length}`)
      .join("|"),
  async () => {
    if (!pinnedToBottom) return;
    await nextTick();
    scroller.value?.scrollTo({ top: scroller.value.scrollHeight });
  },
);
onMounted(onScroll);
</script>

<template>
  <div ref="scroller" class="conversation-view" @scroll="onScroll">
    <div v-if="!session.messages.length" class="conversation-empty">
      <MessageCircleMore :size="30" />
      <strong>从这里开始工作</strong>
      <p>对话、工具执行和知识库结果会留在同一条上下文里。</p>
    </div>
    <div v-else class="message-list">
      <MessageItem
        v-for="message in session.messages"
        :key="message.id"
        :message="message"
      />
    </div>
  </div>
</template>
