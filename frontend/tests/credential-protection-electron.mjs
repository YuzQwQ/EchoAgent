import { _electron as electron } from "playwright";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs/promises";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

// Loopback protocol fixture, synthetic credentials only; no model or screen capture.
const root = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../..",
);
const output = path.join(root, "output/remediation-phase1");
await fs.mkdir(output, { recursive: true });
const access = "integration-private-access";
const admin = "integration-private-admin";
const urls = [];
const tickets = [];
const sockets = new Set();
let mode = "ok";
let acceptedSocket;
const server = http.createServer((req, res) => {
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader(
    "Access-Control-Allow-Headers",
    "X-Access-Token, X-Admin-Token, Content-Type",
  );
  res.setHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
  if (req.method === "OPTIONS") {
    res.writeHead(204);
    res.end();
    return;
  }
  res.setHeader("Content-Type", "application/json");
  if (req.url === "/auth/ws-ticket") {
    tickets.push({
      access: req.headers["x-access-token"],
      admin: req.headers["x-admin-token"],
    });
    res.writeHead(mode === "ok" ? 200 : 403);
    res.end(
      JSON.stringify(
        mode === "ok"
          ? { ticket: "integration_ticket" }
          : { detail: "Forbidden" },
      ),
    );
  } else if (req.url === "/runtime-config")
    res.end(JSON.stringify({ workspace: { root: "test-workspace" } }));
  else {
    res.writeHead(404);
    res.end("{}");
  }
});
server.on("upgrade", (req, socket) => {
  urls.push(req.url);
  if (
    new URL(req.url, "http://localhost").searchParams.get("ticket") !==
    "integration_ticket"
  ) {
    socket.destroy();
    return;
  }
  const accept = crypto
    .createHash("sha1")
    .update(
      req.headers["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11",
    )
    .digest("base64");
  socket.write(
    `HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`,
  );
  acceptedSocket = socket;
  sockets.add(socket);
  socket.on("error", () => {});
  socket.on("close", () => sockets.delete(socket));
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const port = server.address().port;
const env = {
  ...process.env,
  ECHO_SERVER_ADDRESS: `http://127.0.0.1:${port}`,
  ECHO_FORCE_SERVER: "1",
  ECHO_DESKTOP_USER_DATA: path.join(output, "profile"),
};
delete env.ELECTRON_RUN_AS_NODE;
delete env.ECHO_DEV_RENDERER_URL;
const app = await electron.launch({
  args: ["."],
  cwd: path.join(root, "frontend"),
  env,
});
try {
  const page = await app.firstWindow();
  const rendererErrors = [];
  page.on("pageerror", (error) => rendererErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") rendererErrors.push(message.text());
  });
  await page.locator(".daily-view").waitFor();
  await page.evaluate(
    ({ access, admin }) => {
      localStorage.setItem("echo_access_token", access);
      localStorage.setItem("echo_admin_token", admin);
    },
    { access, admin },
  );
  await page.reload();
  await page.waitForFunction(() => window.echoRuntime.client.isConnected());
  assert.ok(
    tickets.some((entry) => entry.access === access && entry.admin === admin),
  );
  assert.ok(urls.some((url) => url.includes("ticket=integration_ticket")));

  await page
    .locator(".daily-toolbar button")
    .nth(4)
    .evaluate((button) => button.click());
  await page.locator(".workbench-view").waitFor();
  const sendEvent = (event) => {
    const bytes = Buffer.from(JSON.stringify(event));
    const prefix = bytes.length < 126 ? Buffer.from([0x81, bytes.length])
      : Buffer.from([0x81, 126, bytes.length >> 8, bytes.length & 255]);
    acceptedSocket.write(Buffer.concat([prefix, bytes]));
  };
  await page.evaluate(() => {
    window.__serviceEvents = [];
    window.echoRuntime.client.subscribe((event) => window.__serviceEvents.push(event));
  });
  sendEvent({ type: "chunk", content: "Fixture text continues despite speech failure. " });
  await page.locator(".stream-caret").waitFor();
  sendEvent({ type: "warning", service: "tts", error_type: "timeout", content: "语音暂不可用，文字继续。" });
  await page.getByRole("status").filter({ hasText: "语音暂不可用" }).waitFor();
  assert.equal(await page.locator(".stream-caret").count(), 1, "warning must not stop text streaming");
  sendEvent({ type: "chunk", content: "Fixture text completed." });
  sendEvent({ type: "done" });
  await page.locator(".stream-caret").waitFor({ state: "detached" });
  await page.getByRole("button", { name: "知道了", exact: true }).click();
  sendEvent({ type: "chunk", content: "Fixture interrupted partial text. " });
  await page.locator(".stream-caret").waitFor();
  sendEvent({ type: "error", service: "llm", error_type: "timeout", retryable: false, partial: true, content: "Fixture generation interrupted" });
  await page.getByText("Fixture generation interrupted", { exact: true }).waitFor();
  await page.locator(".stream-caret").waitFor({ state: "detached" });
  const serviceEvents = await page.evaluate(() => window.__serviceEvents);
  assert.equal(serviceEvents.filter((event) => event.type === "assistant_done").length, 1);
  assert.ok(serviceEvents.some((event) => event.type === "service_warning" && event.service === "tts"));
  assert.ok(serviceEvents.some((event) => event.type === "error" && event.partial && event.errorType === "timeout"));
  console.log("Service errors Electron checks passed: visible speech warning preserves stream; partial model failure ends typing without success.");
  await page.getByRole("button", { name: /运行日志/ }).click();
  const body = Buffer.from(
    JSON.stringify({
      type: "trace_event",
      event: "credential_probe",
      level: "info",
      message: `credentials ${access} ${admin}; Bearer other-bearer; api_key=plain-key`,
    }),
  );
  const header =
    body.length < 126
      ? Buffer.from([0x81, body.length])
      : Buffer.from([0x81, 126, body.length >> 8, body.length & 255]);
  acceptedSocket.write(Buffer.concat([header, body]));
  await page.getByText("credential_probe", { exact: true }).waitFor();
  const assertRedacted = (text) => {
    for (const secret of [access, admin, "other-bearer", "plain-key"])
      assert.ok(!text.includes(secret));
    assert.ok(text.includes("[REDACTED]"));
  };
  assertRedacted(await page.locator(".trace-view").innerText());
  await page.evaluate(() =>
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: async (text) => {
          window.__traceCopied = text;
        },
      },
    }),
  );
  await page.getByTitle("复制日志", { exact: true }).click();
  assertRedacted(await page.evaluate(() => window.__traceCopied));
  const detached = app.waitForEvent("window");
  await page.getByTitle("分离日志窗口").click();
  const trace = await detached;
  trace.on("pageerror", (error) => rendererErrors.push(error.message));
  try {
    await trace
      .getByText("credential_probe", { exact: true })
      .waitFor({ timeout: 5000 });
  } catch (error) {
    console.log(
      JSON.stringify({
        rendererErrors,
        detachedBody: await trace.locator("body").innerText(),
      }),
    );
    throw error;
  }
  assertRedacted(await trace.locator(".detached-trace").innerText());
  await trace.screenshot({ path: path.join(output, "trace-redacted.png") });
  await trace.close();

  mode = "forbidden";
  const beforeFailure = urls.length;
  const beforeTickets = tickets.length;
  await page.evaluate(() => window.echoRuntime.client.connect());
  assert.equal(urls.length, beforeFailure);
  assert.equal(
    await page.evaluate(() => window.echoRuntime.client.isConnected()),
    false,
  );
  const deadline = Date.now() + 6000;
  while (tickets.length < beforeTickets + 2 && Date.now() < deadline)
    await new Promise((resolve) => setTimeout(resolve, 100));
  assert.ok(tickets.length >= beforeTickets + 2, "ticket request is retried");
  assert.equal(
    urls.length,
    beforeFailure,
    "failed ticket retries never open WebSockets",
  );
  mode = "ok";
  await page.evaluate(() => window.echoRuntime.client.connect());
  await page.waitForFunction(() => window.echoRuntime.client.isConnected());
  for (const url of urls) {
    assert.ok(!url.includes(access) && !url.includes(admin));
    const params = new URL(url, "http://localhost").searchParams;
    assert.ok(!params.has("access_token") && !params.has("admin_token"));
  }
  console.log(
    "Credential protection Electron checks passed: real HTTP headers/ticket-only WS, failed auth retry, recovery, redacted render/copy/detached trace.",
  );
} finally {
  await app.close();
  for (const socket of sockets) socket.destroy();
  await new Promise((resolve) => server.close(resolve));
}
