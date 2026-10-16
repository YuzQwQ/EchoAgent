import { createApp, nextTick } from "vue";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import LearningReview from "../components/workbench/LearningReview.vue";
import { fetchLearningCandidates } from "../services/learning";
import type { LearningCandidate } from "../types/learning";
import { useLearningStore } from "./learning";
import { useTraceStore } from "./trace";

const candidate: LearningCandidate = {
  id: "lc_test",
  kind: "memory",
  title: "简短确认偏好",
  content: "日常确认使用简短中文。",
  reason: "稳定的用户偏好",
  status: "pending",
  created_at: "2026-07-15T08:00:00.000Z",
  reviewed_at: null,
  review_note: "",
};

const visualCandidate: LearningCandidate = {
  id: "lc_visual",
  kind: "skill",
  skill_type: "visual",
  title: "识别未翻开的扫雷格子",
  content: "1. 优先选择深色且有凸起边框的格子。",
  reason: "用户纠正了重复点击。",
  status: "pending",
  created_at: "2026-09-16T08:00:00.000Z",
  reviewed_at: null,
  review_note: "",
  metadata: {
    target_scope: "极简扫雷",
    task_cues: ["扫雷", "未翻开格子"],
    rules: ["优先选择深色且有凸起边框的格子。"],
    feedback_ids: ["vf_test"],
    supersedes: null,
  },
};

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: vi.fn().mockResolvedValue(body),
  } as unknown as Response;
}

function listBody() {
  return {
    ok: true,
    enabled: true,
    visual_learning_enabled: true,
    workspace_root: "D:/Echo workspace",
    status: "pending",
    candidates: [candidate],
  };
}

describe("governed learning frontend", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("echo_access_token", "read-token");
    localStorage.setItem("echo_admin_token", "admin-token");
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("service sends read authorization and selected status", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(response(listBody()));

    const result = await fetchLearningCandidates(
      "127.0.0.1:18000",
      "approved",
      "read-token",
      "admin-token",
    );

    expect(result.candidates).toHaveLength(1);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:18000/learning-candidates?status=approved",
      expect.objectContaining({
        headers: expect.objectContaining({
          "X-Access-Token": "read-token",
          "X-Admin-Token": "admin-token",
        }),
      }),
    );
  });

  it("store updates only after successful review and emits sanitized trace", async () => {
    const reviewed = { ...candidate, status: "approved" as const };
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response(listBody()))
      .mockResolvedValueOnce(
        response({
          ok: true,
          changed: true,
          candidate: reviewed,
          trace_event: {
            type: "trace_event",
            event: "learning_candidate_reviewed",
            candidate_id: candidate.id,
            status: "approved",
          },
        }),
      );
    const learning = useLearningStore();
    const trace = useTraceStore();
    await learning.reload();

    const ok = await learning.review(candidate.id, "approve");

    expect(ok).toBe(true);
    expect(learning.candidates).toHaveLength(0);
    expect(trace.events.at(-1)?.event).toBe("learning_candidate_reviewed");
  });

  it("failed review preserves the pending candidate", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response(listBody()))
      .mockResolvedValueOnce(
        response(
          { detail: { message: "Forbidden", error_type: "forbidden" } },
          403,
        ),
      );
    const learning = useLearningStore();
    await learning.reload();

    const ok = await learning.review(candidate.id, "reject");

    expect(ok).toBe(false);
    expect(learning.candidates).toEqual([candidate]);
    expect(learning.error).toContain("Forbidden");
  });

  it("component renders readable candidate details and pending controls", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(response(listBody()));
    const root = document.createElement("div");
    document.body.appendChild(root);
    const app = createApp(LearningReview);
    app.use(createPinia());
    app.mount(root);

    await new Promise((resolve) => setTimeout(resolve, 0));
    await nextTick();

    expect(root.textContent).toContain(candidate.title);
    expect(root.textContent).toContain(candidate.content);
    expect(root.querySelector("button.approve")?.getAttribute("title")).toBe(
      "批准候选",
    );
    expect(root.querySelector("button.reject")?.getAttribute("title")).toBe(
      "拒绝候选",
    );
    app.unmount();
    root.remove();
  });

  it("renders visual Skill metadata without raw JSON and keeps general candidates compatible", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      response({ ...listBody(), candidates: [candidate, visualCandidate] }),
    );
    const root = document.createElement("div");
    document.body.appendChild(root);
    const app = createApp(LearningReview);
    app.use(createPinia());
    app.mount(root);

    await new Promise((resolve) => setTimeout(resolve, 0));
    await nextTick();

    expect(root.textContent).toContain("视觉技能");
    expect(root.textContent).toContain("极简扫雷");
    expect(root.textContent).toContain("任务线索");
    expect(root.textContent).toContain("优先选择深色且有凸起边框的格子");
    expect(root.textContent).toContain(candidate.content);
    expect(root.textContent).not.toContain('"target_scope"');
    app.unmount();
    root.remove();
  });
});
