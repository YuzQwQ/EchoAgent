import { defineStore } from "pinia";
import { ref } from "vue";
import {
  fetchLearningCandidates,
  reviewLearningCandidate,
} from "../services/learning";
import type {
  LearningCandidate,
  LearningReviewDecision,
  LearningStatusFilter,
} from "../types/learning";
import { useSettingsStore } from "./settings";
import { useTraceStore } from "./trace";

export const useLearningStore = defineStore("learning", () => {
  const candidates = ref<LearningCandidate[]>([]);
  const filter = ref<LearningStatusFilter>("pending");
  const workspaceRoot = ref("");
  const enabled = ref(true);
  const visualLearningEnabled = ref(false);
  const loading = ref(false);
  const reviewingId = ref("");
  const error = ref("");

  async function reload(
    nextFilter: LearningStatusFilter = filter.value,
  ): Promise<void> {
    const settings = useSettingsStore();
    filter.value = nextFilter;
    loading.value = true;
    error.value = "";
    try {
      const response = await fetchLearningCandidates(
        settings.values.serverAddress,
        nextFilter,
        settings.values.accessToken,
        settings.values.adminToken,
      );
      candidates.value = response.candidates;
      workspaceRoot.value = response.workspace_root;
      enabled.value = response.enabled;
      visualLearningEnabled.value = response.visual_learning_enabled;
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : String(cause);
    } finally {
      loading.value = false;
    }
  }

  async function review(
    candidateId: string,
    decision: LearningReviewDecision,
    note = "",
  ): Promise<boolean> {
    const settings = useSettingsStore();
    const trace = useTraceStore();
    reviewingId.value = candidateId;
    error.value = "";
    try {
      const response = await reviewLearningCandidate(
        settings.values.serverAddress,
        candidateId,
        decision,
        note,
        settings.values.adminToken,
      );
      const index = candidates.value.findIndex(
        (item) => item.id === candidateId,
      );
      if (index >= 0) {
        if (
          filter.value === "all" ||
          filter.value === response.candidate.status
        ) {
          candidates.value[index] = response.candidate;
        } else {
          candidates.value.splice(index, 1);
        }
      }
      trace.add(response.trace_event);
      return true;
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : String(cause);
      return false;
    } finally {
      reviewingId.value = "";
    }
  }

  return {
    candidates,
    filter,
    workspaceRoot,
    enabled,
    visualLearningEnabled,
    loading,
    reviewingId,
    error,
    reload,
    review,
  };
});
