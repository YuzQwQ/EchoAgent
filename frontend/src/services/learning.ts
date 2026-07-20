import { normalizeServerAddress } from "./runtimeConfig";
import type {
  LearningCandidateListResponse,
  LearningReviewDecision,
  LearningReviewResponse,
  LearningStatusFilter,
} from "../types/learning";

function authHeaders(accessToken: string, adminToken = ""): HeadersInit {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (accessToken) headers["X-Access-Token"] = accessToken;
  if (adminToken) headers["X-Admin-Token"] = adminToken;
  return headers;
}

async function responseError(
  response: Response,
  fallback: string,
): Promise<Error> {
  try {
    const payload = await response.json();
    const detail = payload?.detail;
    const message =
      (typeof detail === "object" && detail?.message) ||
      (typeof detail === "string" && detail) ||
      fallback;
    return new Error(`${message} (HTTP ${response.status})`);
  } catch {
    return new Error(`${fallback} (HTTP ${response.status})`);
  }
}

export async function fetchLearningCandidates(
  serverAddress: string,
  status: LearningStatusFilter,
  accessToken: string,
  adminToken = "",
): Promise<LearningCandidateListResponse> {
  const { baseUrl } = normalizeServerAddress(serverAddress);
  const response = await fetch(
    `${baseUrl}/learning-candidates?status=${encodeURIComponent(status)}`,
    { headers: authHeaders(accessToken, adminToken) },
  );
  if (!response.ok) throw await responseError(response, "读取学习候选失败");
  return response.json() as Promise<LearningCandidateListResponse>;
}

export async function reviewLearningCandidate(
  serverAddress: string,
  candidateId: string,
  decision: LearningReviewDecision,
  note: string,
  adminToken: string,
): Promise<LearningReviewResponse> {
  const { baseUrl } = normalizeServerAddress(serverAddress);
  const response = await fetch(
    `${baseUrl}/learning-candidates/${encodeURIComponent(candidateId)}/review`,
    {
      method: "POST",
      headers: authHeaders("", adminToken),
      body: JSON.stringify({ decision, note: note || null }),
    },
  );
  if (!response.ok) throw await responseError(response, "审核学习候选失败");
  return response.json() as Promise<LearningReviewResponse>;
}
