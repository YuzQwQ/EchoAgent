import { _electron as electron } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";

const outputDir = path.resolve("../output/electron-smoke");
await fs.mkdir(outputDir, { recursive: true });

const env = { ...process.env };
delete env.ELECTRON_RUN_AS_NODE;
const app = await electron.launch({ args: ["."], cwd: process.cwd(), env });

try {
  const page = await app.firstWindow();
  await page.waitForSelector(".daily-view", { timeout: 15_000 });
  await page.waitForTimeout(1_500);

  let dailyBounds = await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].getBounds(),
  );
  assert.ok(Math.abs(dailyBounds.width - 380) <= 2);
  assert.ok(Math.abs(dailyBounds.height - 570) <= 2);
  assert.ok(await page.locator("canvas").count(), "Live2D canvas should exist");
  const handoffApi = await page.evaluate(() => ({
    prepare: typeof window.echoDesktop.prepareVisualExecution,
    restore: typeof window.echoDesktop.restoreVisualExecution,
  }));
  assert.deepEqual(handoffApi, { prepare: "function", restore: "function" });
  assert.equal(
    await page.evaluate(() => window.echoDesktop.prepareVisualExecution()),
    true,
  );
  await page.waitForTimeout(150);
  const yieldedState = await app.evaluate(({ BrowserWindow }) => {
    const window = BrowserWindow.getAllWindows()[0];
    return { visible: window.isVisible(), alwaysOnTop: window.isAlwaysOnTop() };
  });
  assert.deepEqual(yieldedState, { visible: false, alwaysOnTop: false });
  assert.equal(
    await page.evaluate(() => window.echoDesktop.restoreVisualExecution()),
    true,
  );
  await page.waitForTimeout(150);
  const restoredHandoffState = await app.evaluate(({ BrowserWindow }) => {
    const window = BrowserWindow.getAllWindows()[0];
    return { visible: window.isVisible(), alwaysOnTop: window.isAlwaysOnTop() };
  });
  assert.deepEqual(restoredHandoffState, { visible: true, alwaysOnTop: true });
  await page.screenshot({ path: path.join(outputDir, "daily.png") });

  const systemCursor = await app.evaluate(({ screen }) =>
    screen.getCursorScreenPoint(),
  );
  await app.evaluate(({ BrowserWindow }, cursor) => {
    const window = BrowserWindow.getAllWindows()[0];
    const bounds = window.getBounds();
    window.setPosition(
      Math.round(cursor.x - bounds.width / 2),
      Math.round(cursor.y - 20),
      false,
    );
  }, systemCursor);
  await page.waitForTimeout(150);
  dailyBounds = await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].getBounds(),
  );
  const cursorInWindow = {
    x: systemCursor.x - dailyBounds.x,
    y: systemCursor.y - dailyBounds.y,
  };
  assert.ok(cursorInWindow.x >= 0 && cursorInWindow.x <= dailyBounds.width);
  assert.ok(cursorInWindow.y >= 0 && cursorInWindow.y <= 88);

  const dragRegion = page.locator(".daily-drag-region");
  const dragRegionBounds = await dragRegion.boundingBox();
  assert.ok(dragRegionBounds, "Daily drag region should exist");
  await expectClass(dragRegion, "is-pointer-near", true);
  await page.waitForTimeout(1_000);
  await expectClass(dragRegion, "is-pointer-near", true);
  const dragHintOpacity = await dragRegion.evaluate((element) =>
    Number.parseFloat(getComputedStyle(element, "::after").opacity),
  );
  assert.ok(
    dragHintOpacity >= 0.9,
    `Drag hint should be visible on hover, got opacity ${dragHintOpacity}`,
  );

  const toolbar = page.locator(".daily-toolbar");
  await page.waitForTimeout(1_600);
  await expectClass(toolbar, "is-visible", false);
  const rendererSize = await page.evaluate(() => ({
    width: window.innerWidth,
    height: window.innerHeight,
  }));
  await page.mouse.move(rendererSize.width / 2, rendererSize.height - 20);
  await expectClass(toolbar, "is-visible", true);

  await page.evaluate(() => {
    window.echoRuntime.client.disconnect();
    window.echoRuntime.client.socket = {
      readyState: WebSocket.OPEN,
      send() {},
      close() {},
    };
    window.echoRuntime.client.emit({ type: "connected" });
    window.echoRuntime.client.sendControlLeaseConfirmation = () => true;
    window.echoRuntime.client.handleMessage(
      JSON.stringify({
        type: "control_lease_confirmation_required",
        confirmation_id: "smoke-confirmation",
        lease_request_id: "smoke-request",
        tool: "start_visual_control_session",
        runtime_mode: "chat",
        target: "Smoke Game",
        allowed_actions: ["click"],
        allowed_keys: [],
        allowed_buttons: ["left"],
        duration_seconds: 30,
        max_actions: 5,
        max_cycles: 5,
        cadence_ms: 800,
        emergency_stop: "Stop revokes the lease before releasing input.",
        message: "Approve bounded visual control.",
        expires_at: new Date(Date.now() + 30_000).toISOString(),
      }),
    );
  });
  await page.waitForSelector(".control-lease-dialog");
  assert.match(
    await page.locator(".control-lease-dialog").innerText(),
    /Smoke Game/,
  );
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(outputDir, "lease-review.png") });

  await openWorkbench(page);
  await page.waitForSelector(".workbench-view");
  await page.waitForTimeout(500);
  assert.match(
    await page.locator(".control-lease-dialog").innerText(),
    /Smoke Game/,
  );
  await page.keyboard.press("Escape");
  await page.waitForSelector(".control-lease-dialog", { state: "detached" });

  const workbenchBounds = await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].getBounds(),
  );
  assert.ok(workbenchBounds.width >= 960 && workbenchBounds.height >= 720);
  const workbenchWindowState = await app.evaluate(({ BrowserWindow }) => {
    const window = BrowserWindow.getAllWindows()[0];
    return {
      visible: window.isVisible(),
      focusable: window.isFocusable(),
      focused: window.isFocused(),
    };
  });
  assert.deepEqual(workbenchWindowState, {
    visible: true,
    focusable: true,
    focused: true,
  });

  await page.evaluate(() => {
    window.echoRuntime.client.handleMessage(
      JSON.stringify({
        type: "control_event",
        event: "control_session_started",
        level: "info",
        timestamp: new Date().toISOString(),
        message: "Visual control session started",
        session_id: "smoke-session",
        lease_id: "smoke-lease",
        state: "running",
        target: "Smoke Game",
        objective: "Open one safe tile",
        cycle_count: 0,
        action_count: 0,
        remaining_actions: 5,
        remaining_cycles: 5,
        expires_in_seconds: 30,
        allowed_actions: ["click"],
        allowed_keys: [],
        allowed_buttons: ["left"],
        visual_learning_enabled: true,
        visual_skill_count: 1,
        visual_skill_ids: ["lc_smoke_visual"],
        history: [
          {
            cycle: 1,
            scene_summary: "A board cell was visible",
            action: [
              {
                type: "click",
                x: 0.5,
                y: 0.6,
                button: "left",
                clicks: 1,
              },
            ],
            expected_change: "One unrevealed cell opens",
            outcome: "No visible change was observed",
            success: false,
            error_type: "effect_not_observed",
          },
        ],
      }),
    );
  });
  await page.getByText("窗口控制", { exact: true }).click();
  await page.waitForSelector(".control-session-band");
  assert.match(
    await page.locator(".control-session-band").innerText(),
    /Smoke Game/,
  );
  await page.waitForSelector(".control-feedback-section");
  assert.match(
    await page.locator(".control-feedback-section").innerText(),
    /第 1 轮/,
  );
  await page.screenshot({
    path: path.join(outputDir, "workbench-control.png"),
  });

  await page.getByText("返回日常模式").click();
  await page.waitForSelector(".daily-view");
  await page.waitForTimeout(500);
  await page.waitForSelector(".daily-control-indicator");
  assert.match(
    await page.locator(".daily-control-indicator").innerText(),
    /Smoke Game/,
  );
  await page.screenshot({ path: path.join(outputDir, "daily-control.png") });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const reducedTransitionSeconds = await page
    .locator(".daily-control-indicator")
    .evaluate((element) => {
      const raw = getComputedStyle(element)
        .transitionDuration.split(",")[0]
        .trim();
      return raw.endsWith("ms")
        ? Number.parseFloat(raw) / 1000
        : Number.parseFloat(raw);
    });
  assert.ok(
    reducedTransitionSeconds <= 0.001,
    `Reduced motion transition remained ${reducedTransitionSeconds}s`,
  );
  await page.evaluate(() => {
    window.__smokeControlCommands = [];
    window.echoRuntime.client.sendControlCommand = (command) => {
      window.__smokeControlCommands.push(command);
      return true;
    };
  });
  await page.getByTitle("紧急停止连续控制").click();
  assert.deepEqual(await page.evaluate(() => window.__smokeControlCommands), [
    "emergency_stop",
  ]);

  const restoredBounds = await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].getBounds(),
  );
  for (const key of ["x", "y", "width", "height"]) {
    assert.ok(
      Math.abs(restoredBounds[key] - dailyBounds[key]) <= 1,
      `${key} drifted by more than one device pixel`,
    );
  }

  await openWorkbench(page);
  await page.waitForSelector(".workbench-view");
  assert.ok(
    await page.locator(".control-nav-button.live").count(),
    "Active control state should persist in workbench",
  );
  await page.getByText("返回日常模式").click();
  await page.waitForSelector(".daily-view");
  await page.waitForTimeout(500);
  const secondRestore = await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].getBounds(),
  );
  assert.deepEqual(secondRestore, restoredBounds);

  console.log(
    `Electron smoke passed: daily ${dailyBounds.width}x${dailyBounds.height}, workbench ${workbenchBounds.width}x${workbenchBounds.height}`,
  );
} finally {
  await app.close();
}

async function openWorkbench(page) {
  await page
    .locator(".daily-toolbar button")
    .nth(4)
    .evaluate((button) => button.click());
}

async function expectClass(locator, className, expected) {
  await locator.waitFor();
  const deadline = Date.now() + 2_000;
  while (Date.now() < deadline) {
    if (
      (await locator.evaluate(
        (element, name) => element.classList.contains(name),
        className,
      )) === expected
    )
      return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  assert.fail(
    `Expected .${className} to be ${expected ? "present" : "absent"}`,
  );
}
