import type { TraceEvent } from "./messages";

export type LearningKind = "memory" | "skill";
export type LearningStatus = "pending" | "approved" | "rejected";
export type LearningStatusFilter = LearningStatus | "all";
export type LearningReviewDecision = "approve" | "reject";

export interface LearningCandidate {
  id: string;
  kind: LearningKind;
  title: string;
  content: string;
  reason: string;
  status: LearningStatus;
  created_at: string;
  reviewed_at: string | null;
  review_note: string;
}

export interface LearningCandidateListResponse {
  ok: boolean;
  enabled: boolean;
  workspace_root: string;
  status: LearningStatusFilter;
  candidates: LearningCandidate[];
}

export interface LearningReviewResponse {
  ok: boolean;
  changed: boolean;
  candidate: LearningCandidate;
  trace_event: TraceEvent;
}
