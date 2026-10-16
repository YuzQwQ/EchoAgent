import { beforeEach, describe, expect, it } from "vitest";
import { loadSettings } from "./storage";

describe("launcher server selection", () => {
  beforeEach(() => {
    localStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("keeps the user's saved address for ordinary desktop launches", () => {
    localStorage.setItem("echo_server_address", "https://saved.example");
    window.history.replaceState({}, "", "/?server=127.0.0.1:18000");
    expect(loadSettings().serverAddress).toBe("https://saved.example");
  });

  it("connects a managed launcher session to its explicit server without overwriting storage", () => {
    localStorage.setItem("echo_server_address", "https://saved.example");
    window.history.replaceState(
      {},
      "",
      "/?server=http%3A%2F%2F127.0.0.1%3A19080&forceServer=1",
    );
    expect(loadSettings().serverAddress).toBe("http://127.0.0.1:19080");
    expect(localStorage.getItem("echo_server_address")).toBe(
      "https://saved.example",
    );
  });
});
