import { _electron as electron } from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';

const outputDir = path.resolve('../output/electron-smoke');
await fs.mkdir(outputDir, { recursive: true });

const env = { ...process.env };
delete env.ELECTRON_RUN_AS_NODE;
const app = await electron.launch({ args: ['.'], cwd: process.cwd(), env });

try {
  const page = await app.firstWindow();
  await page.waitForSelector('[title="打开工作台"]', { timeout: 15_000 });
  await page.waitForTimeout(1_500);

  const dailyBounds = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].getBounds());
  assert.ok(Math.abs(dailyBounds.width - 380) <= 2);
  assert.ok(Math.abs(dailyBounds.height - 600) <= 2);
  assert.ok(await page.locator('canvas').count(), 'Live2D canvas should exist');
  await page.screenshot({ path: path.join(outputDir, 'daily.png') });

  const toolbar = page.locator('.daily-toolbar');
  await page.waitForTimeout(1_600);
  await expectClass(toolbar, 'is-visible', false);
  const rendererSize = await page.evaluate(() => ({ width: window.innerWidth, height: window.innerHeight }));
  await page.mouse.move(rendererSize.width / 2, rendererSize.height - 20);
  await expectClass(toolbar, 'is-visible', true);

  await page.getByTitle('打开工作台').click();
  await page.waitForSelector('.workbench-view');
  await page.waitForTimeout(500);
  const workbenchBounds = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].getBounds());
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
  await page.screenshot({ path: path.join(outputDir, 'workbench.png') });

  await page.getByText('返回日常模式').click();
  await page.waitForSelector('.daily-view');
  await page.waitForTimeout(500);
  const restoredBounds = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].getBounds());
  for (const key of ['x', 'y', 'width', 'height']) {
    assert.ok(Math.abs(restoredBounds[key] - dailyBounds[key]) <= 1, `${key} drifted by more than one device pixel`);
  }

  await page.getByTitle('打开工作台').click();
  await page.waitForSelector('.workbench-view');
  await page.getByText('返回日常模式').click();
  await page.waitForSelector('.daily-view');
  await page.waitForTimeout(500);
  const secondRestore = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].getBounds());
  assert.deepEqual(secondRestore, restoredBounds);

  console.log(`Electron smoke passed: daily ${dailyBounds.width}x${dailyBounds.height}, workbench ${workbenchBounds.width}x${workbenchBounds.height}`);
} finally {
  await app.close();
}

async function expectClass(locator, className, expected) {
  await locator.waitFor();
  const deadline = Date.now() + 2_000;
  while (Date.now() < deadline) {
    if ((await locator.evaluate((element, name) => element.classList.contains(name), className)) === expected) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  assert.fail(`Expected .${className} to be ${expected ? 'present' : 'absent'}`);
}
