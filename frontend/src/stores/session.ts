import { defineStore } from "pinia";
import { computed, ref } from "vue";
import type { ChatMessage } from "../types/messages";
import type { AgentClient } from "../services/agentClient";
import { useRuntimeStore } from "./runtime";

let nextMessageId = 1;
const id = () => `message_${nextMessageId++}`;

export const useSessionStore = defineStore("session", () => {
  const messages = ref<ChatMessage[]>([]);
  const activeAssistantId = ref<string | null>(null);
  let client: AgentClient | null = null;
  const runtime = useRuntimeStore();

  const recentMessages = computed(() => messages.value.slice(-10));

  function bindClient(value: AgentClient): void {
    client = value;
  }

  function add(
    role: ChatMessage["role"],
    content: string,
    state: ChatMessage["state"] = "complete",
  ): ChatMessage {
    const message: ChatMessage = {
      id: id(),
      role,
      content,
      createdAt: new Date().toISOString(),
      state,
    };
    messages.value.push(message);
    return message;
  }

  function addUserInput(content: string): void {
    const normalized = content.trim();
    if (!normalized) return;
    const recent = messages.value.at(-1);
    if (
      recent?.role === "user" &&
      recent.content === normalized &&
      Date.now() - Date.parse(recent.createdAt) < 3000
    )
      return;
    add("user", normalized);
  }

  function sendText(content: string): boolean {
    const normalized = content.trim();
    if (!normalized || !client?.isConnected()) {
      runtime.notice = normalized
        ? "Echo 当前未连接，消息没有发送。"
        : runtime.notice;
      return false;
    }
    if (!client.sendText(normalized)) return false;
    add("user", normalized);
    return true;
  }

  function sendImage(dataUrl: string): boolean {
    if (!client?.sendImage(dataUrl)) return false;
    add("user", "[图片]");
    return true;
  }

  function startAssistant(): void {
    if (activeAssistantId.value) return;
    const message = add("assistant", "", "streaming");
    activeAssistantId.value = message.id;
    runtime.generating = true;
  }

  function appendAssistant(content: string): void {
    if (!activeAssistantId.value) startAssistant();
    const message = messages.value.find(
      (item) => item.id === activeAssistantId.value,
    );
    if (message) message.content += content;
  }

  function finishAssistant(): void {
    const message = messages.value.find(
      (item) => item.id === activeAssistantId.value,
    );
    if (message) message.state = "complete";
    activeAssistantId.value = null;
    runtime.generating = false;
  }

  function failAssistant(message: string): void {
    const active = messages.value.find(
      (item) => item.id === activeAssistantId.value,
    );
    if (active) active.state = "failed";
    activeAssistantId.value = null;
    runtime.generating = false;
    add("system", message, "failed");
  }

  function clear(): void {
    messages.value = [];
    activeAssistantId.value = null;
  }

  function currentTurnText(): string {
    const index = messages.value
      .map((message) => message.role)
      .lastIndexOf("user");
    const turn =
      index >= 0 ? messages.value.slice(index) : messages.value.slice(-1);
    return turn
      .filter((message) => message.content.trim())
      .map((message) => {
        const label =
          message.role === "user"
            ? "我"
            : message.role === "assistant"
              ? "Echo"
              : "系统";
        return `${label}：${message.content.trim()}`;
      })
      .join("\n\n");
  }

  return {
    messages,
    recentMessages,
    bindClient,
    add,
    addUserInput,
    sendText,
    sendImage,
    startAssistant,
    appendAssistant,
    finishAssistant,
    failAssistant,
    clear,
    currentTurnText,
  };
});
