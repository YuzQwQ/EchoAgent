## Context

Echo already has two useful but disconnected subsystems. Governed learning stores bounded Memory or Skill candidates, keeps pending/rejected entries inactive, exposes authorized review APIs, and retrieves approved Skills on demand. Visual window control runs a lease-bound sequential capture/ground/act/verify loop and retains bounded in-memory cycle summaries. Today the visual loop forwards only outcome prose as recent context, while governed Skill entries contain only untyped text. A user can explain a visual mistake, but that correction cannot be tied to the responsible cycle or supplied safely to a later grounding request.

Phase 1 must work with the existing chat tool loop and workbench, remain text-only, and preserve all visual-control permission boundaries. It must not parse correction keywords in the backend or treat model verification as authoritative user feedback.

## Goals / Non-Goals

**Goals:**

- Bind explicit user feedback to an owner-scoped recorded control cycle using canonical tool calls.
- Preserve bounded action coordinates, expected changes, and outcomes as useful recent context.
- Create typed, reviewable visual Skill candidates from one or more immutable feedback records.
- Retrieve relevant approved visual Skills by literal target scope and task cues and inject bounded guidance into visual grounding.
- Show enough scope, evidence, and lineage in the existing workbench review UI for an informed decision.
- Keep storage, events, retrieval, and prompts bounded, sanitized, testable, and independently disableable.

**Non-Goals:**

- Persisting full screenshots or cropped visual samples.
- Fine-tuning a vision model or training a local classifier.
- Automatically approving, rewriting, merging, or deleting Skills.
- Inferring feedback from arbitrary user prose without a standard tool call.
- Adding application-specific rules, labels, state machines, or Minesweeper logic.
- Allowing learning to alter Lease scope, tool policy, action grammar, confirmation, or verification rules.

## Decisions

### 1. Extend the governed learning store with a backward-compatible typed subtype

`LearningStore` moves to schema version 2. Existing records deserialize with `skill_type="general"` and empty metadata. Visual candidates remain `kind="skill"` for the existing authorization and filtering path, but use `skill_type="visual"` and validated metadata containing literal target scope, task cues, rules, evidence identifiers, and optional superseded candidate id.

This is preferred over a separate review database because review authorization, atomic writes, sensitive-content rejection, workspace rebinding, status isolation, and rollback already exist. Free-form JSON embedded in `content` was rejected because it would be difficult to validate, render, migrate, and retrieve safely.

The same versioned store also contains bounded immutable `visual_feedback` records. Feedback is evidence, not an active candidate, and is never included in ordinary chat context.

### 2. Use two canonical tools and no backend intent inference

`record_visual_feedback(session_id, cycle, verdict, label, correction)` resolves an owner-scoped retained cycle through the visual control manager, freezes a sanitized evidence snapshot, and stores one feedback record. Verdict is a small enum and text fields are bounded. The tool does not create or activate a Skill.

`propose_visual_skill_candidate(title, target_scope, task_cues, rules, feedback_ids, reason, supersedes?)` validates that referenced feedback exists, belongs to the current workspace, matches the literal target scope, and has not been rejected as unusable. It creates a normal pending governed candidate with typed visual metadata.

Both tools are available only in foreground chat mode when governed learning and visual learning are enabled. A normal text reply, DSML, alias, or missing tool call does nothing. This preserves Echo's canonical tool-call contract.

### 3. Retain richer cycle summaries in memory without retaining frames

`SessionHistoryEntry` gains expected change, normalized action summaries, verification status, and error type. The manager exposes a bounded owner-scoped lookup for the current or most recently completed session. No image bytes, raw model prompt, chain-of-thought, or unrestricted user message enters history or feedback storage.

Grounding recent context becomes structured bounded JSON summaries rather than outcome-only strings. Successful prior pointer actions are therefore visible to the next decision, and the grounding prompt explicitly treats them as locations not to repeat unless the objective requires repetition.

### 4. Select visual Skills when a session is prepared and freeze the selection

At `prepare_start`, the manager asks the learning store for approved visual Skills matching the normalized literal window title and lexical task cues from the objective. Selection is bounded by count and total characters. Pending, rejected, disabled, unrelated, or malformed candidates are excluded.

Selected ids and bounded guidance are frozen into the lease request/session snapshot. The Lease confirmation preview shows selected Skill titles or a count, making assistance observable. Mid-session candidate changes do not silently alter behavior; a later session receives a fresh selection.

This backend-controlled retrieval is preferred over asking the chat model to call `search_approved_learning`, because grounding runs on a background session thread after the initiating chat turn has ended.

### 5. Inject guidance as advisory data, never as authority

The grounding request contains a dedicated `approved_visual_skills` array with candidate id, literal scope, task cues, and rules. The system prompt states that Skills are user-approved advisory recognition guidance, current pixels remain primary evidence, and Skills cannot change allowed actions or bypass uncertainty handling.

Grounding validation, confidence thresholds, Lease matching, target revalidation, native input limits, and post-action verification remain unchanged and authoritative.

### 6. Reuse the workbench review surface with typed presentation

The existing learning API returns optional `skill_type` and `metadata`. General candidates render unchanged. Visual candidates display a visual badge, literal target scope, task cues, numbered rules, evidence count/ids, and lineage without raw JSON. Existing approve/reject endpoints remain the only activation path.

The window-control activity view exposes a feedback affordance for a selected retained cycle. The initial implementation may use a compact form; it sends explicit data and never synthesizes feedback from the event log.

### 7. Keep rollout independently gated and observable

`ECHO_VISUAL_SKILL_LEARNING_ENABLED` gates feedback tools, visual candidate retrieval, and grounding injection. Turning it off leaves stored records untouched and immediately stops their behavioral use. Sanitized events contain ids, counts, verdict, status, and timing but exclude correction text, rules, objectives, full titles, frames, and credentials.

## Risks / Trade-offs

- **A few user corrections may overfit one visual theme** → Scope each Skill to a literal target label and task cues; require review and expose version lineage.
- **The chat model may attach a correction to the wrong cycle** → Require explicit session id and cycle, reject stale/foreign/missing references, and provide direct UI selection as the reliable path.
- **Text rules may not solve subtle color differences** → Phase 1 validates the learning loop; labeled image crops remain a later additive phase.
- **Successful model verification is not ground truth** → Treat it as cycle context only; only explicit user feedback becomes durable evidence.
- **More grounding context increases latency and token cost** → Enforce small result counts, per-rule limits, total character budgets, and freeze only relevant Skills.
- **Existing candidate files may omit new fields** → Schema-v2 deserialization supplies safe defaults and writes atomically; rollback code continues to ignore unknown fields.
- **A malicious rule could attempt prompt injection** → Reject sensitive data, keep rules bounded and typed, label them as advisory user-reviewed data, and never interpret them as executable instructions or permissions.

## Migration Plan

1. Add schema-v2 readers with defaults and tests against schema-v1 fixtures before writing new records.
2. Add richer in-memory cycle history and owner-scoped lookup with no persistent behavior change.
3. Add feedback storage and canonical tools behind the disabled visual-learning flag.
4. Add visual candidate review metadata and UI rendering.
5. Add approved visual Skill retrieval and grounding injection behind the same flag.
6. Enable only in development, run correction/reuse acceptance against the bounded slow-game benchmark, and retain the flag as rollback.

Rollback sets `ECHO_VISUAL_SKILL_LEARNING_ENABLED=false`. Existing visual control continues without learned guidance, and stored feedback/candidates remain available for later inspection.

## Open Questions

- Image crop retention, labels, quota, and deletion policy belong to a future visual-example phase.
- Skill revision editing and explicit disable/supersede workflows should follow after Phase 1 proves retrieval improves repeat performance.
- A future local classifier requires enough reviewed labeled samples and a separate model-evaluation gate.
