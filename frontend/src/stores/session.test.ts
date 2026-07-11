import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useSessionStore } from "./session";

function fakeClient(connected = true) {
  const sent: string[] = [];
  return {
    sent,
    isConnected: () => connected,
    sendText: (text: string) => {
      sent.push(text);
      return connected;
    },
    sendImage: () => connected,
  };
}

describe("SessionStore", () => {
  beforeEach(() => setActivePinia(createPinia()));

  it("uses one send action and inserts the user message once", () => {
    const store = useSessionStore();
    const client = fakeClient();
    store.bindClient(client as any);
    expect(store.sendText("  你好  ")).toBe(true);
    expect(client.sent).toEqual(["你好"]);
    expect(store.messages).toHaveLength(1);
    expect(store.messages[0].content).toBe("你好");
    store.addUserInput("你好");
    expect(store.messages).toHaveLength(1);
  });

  it("assembles streaming chunks into one stable assistant message", () => {
    const store = useSessionStore();
    store.startAssistant();
    const messageId = store.messages[0].id;
    store.appendAssistant("前半段");
    store.appendAssistant("后半段");
    expect(store.messages).toHaveLength(1);
    expect(store.messages[0]).toMatchObject({
      id: messageId,
      content: "前半段后半段",
      state: "streaming",
    });
    store.finishAssistant();
    expect(store.messages[0].state).toBe("complete");
  });

  it("does not present a disconnected send as delivered", () => {
    const store = useSessionStore();
    store.bindClient(fakeClient(false) as any);
    expect(store.sendText("不会发送")).toBe(false);
    expect(store.messages).toHaveLength(0);
  });
});
