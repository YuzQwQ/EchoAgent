<script setup lang="ts">
import { Bot, UserRound, AlertCircle } from "lucide-vue-next";
import type { ChatMessage } from "../../types/messages";
defineProps<{ message: ChatMessage }>();
</script>

<template>
  <article class="message-row" :class="message.role">
    <div class="message-avatar" aria-hidden="true">
      <UserRound v-if="message.role === 'user'" :size="17" />
      <Bot v-else-if="message.role === 'assistant'" :size="17" />
      <AlertCircle v-else :size="17" />
    </div>
    <div class="message-body">
      <div class="message-meta">
        <strong>{{
          message.role === "user"
            ? "我"
            : message.role === "assistant"
              ? "Echo"
              : "系统"
        }}</strong>
        <span>{{
          new Date(message.createdAt).toLocaleTimeString("zh-CN", {
            hour: "2-digit",
            minute: "2-digit",
          })
        }}</span>
      </div>
      <div class="message-content">
        {{ message.content
        }}<span v-if="message.state === 'streaming'" class="stream-caret" />
      </div>
    </div>
  </article>
</template>
