<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { desktop } from "../../services/electronBridge";

const canvas = ref<HTMLCanvasElement | null>(null);
const container = ref<HTMLDivElement | null>(null);
let app: any = null;
let model: any = null;
let unsubscribeMouse = () => {};
let unsubscribeMotion = () => {};
let lipSyncTimer: number | null = null;

function resize(): void {
  if (!app || !model || !container.value) return;
  app.renderer.resize(
    container.value.clientWidth,
    container.value.clientHeight,
  );
  model.scale.set(1);
  const scale = (app.screen.height * 1.55) / model.height;
  model.scale.set(scale);
  model.x = (app.screen.width - model.width) / 2;
  model.y = app.screen.height * 0.04;
}

function triggerMotion(emotion: string): void {
  if (!model) return;
  const motions: Record<string, Array<[string, number]>> = {
    happy: [
      ["FlickUp", 0],
      ["Tap", 1],
      ["Flick", 0],
    ],
    sad: [
      ["FlickDown", 0],
      ["Flick@Body", 0],
    ],
    angry: [["Tap@Body", 0]],
    serious: [["Tap@Body", 0]],
    surprised: [
      ["Tap", 0],
      ["Idle", 1],
    ],
    shy: [["Flick", 0]],
    relaxed: [
      ["Idle", 0],
      ["Idle", 2],
    ],
    idle: [
      ["Idle", 0],
      ["Idle", 2],
    ],
  };
  const candidates = motions[emotion] || motions.idle;
  const [group, index] =
    candidates[Math.floor(Math.random() * candidates.length)];
  model.internalModel.motionManager.startMotion(group, index, 3);
}

function onEmotion(event: Event): void {
  triggerMotion((event as CustomEvent<string>).detail);
}
function openMotionWindow(): void {
  const motions =
    model?.internalModel?.settings?.json?.FileReferences?.Motions ||
    model?.internalModel?.motionManager?.definitions;
  if (motions) desktop.openMotionWindow(motions);
}
function stopLipSync(): void {
  if (lipSyncTimer !== null) window.clearInterval(lipSyncTimer);
  lipSyncTimer = null;
  model?.internalModel?.coreModel?.setParameterValueById("ParamMouthOpenY", 0);
}
function startLipSync(event: Event): void {
  stopLipSync();
  const duration = Number((event as CustomEvent<number>).detail || 0);
  const started = performance.now();
  lipSyncTimer = window.setInterval(() => {
    if (performance.now() - started >= duration * 1000) {
      stopLipSync();
      return;
    }
    model?.internalModel?.coreModel?.setParameterValueById(
      "ParamMouthOpenY",
      Math.random() * 0.8,
    );
  }, 100);
}

onMounted(async () => {
  if (!canvas.value || !container.value || !window.PIXI?.live2d) return;
  app = new window.PIXI.Application({
    view: canvas.value,
    autoStart: true,
    backgroundAlpha: 0,
    resizeTo: container.value,
    resolution: window.devicePixelRatio || 1,
    autoDensity: true,
  });
  const path =
    "../assets/live2d/hiyori/hiyori_pro_zh/runtime/hiyori_pro_t11.model3.json";
  model = await window.PIXI.live2d.Live2DModel.from(path, {});
  app.stage.addChild(model);
  model.interactive = true;
  model.on("pointertap", () =>
    model.internalModel.motionManager.startRandomMotion("Tap"),
  );
  resize();
  window.addEventListener("resize", resize);
  window.addEventListener("echo-emotion", onEmotion);
  window.addEventListener("echo-open-motion-window", openMotionWindow);
  window.addEventListener("echo-lipsync-start", startLipSync);
  window.addEventListener("echo-lipsync-stop", stopLipSync);
  unsubscribeMouse = desktop.onGlobalMouseMove((point) => {
    if (!model?.internalModel?.focusController || point.globalX === undefined)
      return;
    const x = (point.globalX / window.screen.width) * 2 - 1;
    const y = -((point.globalY / window.screen.height) * 2 - 1);
    model.internalModel.focusController.focus(x, y);
  });
  unsubscribeMotion = desktop.onPlayMotion(({ group, index }) => {
    model?.internalModel?.motionManager?.startMotion(group, index, 3);
  });
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", resize);
  window.removeEventListener("echo-emotion", onEmotion);
  window.removeEventListener("echo-open-motion-window", openMotionWindow);
  window.removeEventListener("echo-lipsync-start", startLipSync);
  window.removeEventListener("echo-lipsync-stop", stopLipSync);
  stopLipSync();
  unsubscribeMouse();
  unsubscribeMotion();
  app?.destroy(false, { children: true });
  app = null;
  model = null;
});
</script>

<template>
  <div ref="container" class="live2d-stage"><canvas ref="canvas" /></div>
</template>
