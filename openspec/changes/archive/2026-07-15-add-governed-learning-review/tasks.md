## 1. Learning Domain

- [x] 1.1 Add governed-learning configuration for feature enablement, field limits, store capacity, and approved-context budgets.
- [x] 1.2 Implement typed candidate kind/status/review models and validation errors.
- [x] 1.3 Implement workspace-scoped atomic LearningStore persistence with schema normalization and locking.
- [x] 1.4 Add duplicate prevention, sensitive-content rejection, bounded fields, and pending-only state transitions.
- [x] 1.5 Add unit tests for creation, persistence, duplicate handling, validation, approval, rejection, conflict, and workspace isolation.

## 2. Agent Integration

- [x] 2.1 Add the LEARNING toolset and register canonical `propose_learning_candidate` with explicit metadata and bounded schema.
- [x] 2.2 Ensure the proposal tool returns pending/duplicate structured results and never activates a candidate directly.
- [x] 2.3 Update tool selection and post-tool guidance so Echo distinguishes proposed, approved, and active learning states.
- [x] 2.4 Load only approved bounded Memory/Skill messages into their typed ContextAssembler sources.
- [x] 2.5 Emit sanitized candidate-created and approved-learning-context Trace events.
- [x] 2.6 Refresh LearningStore and tool bindings when the workspace changes, and disable registration/context injection behind the feature flag.
- [x] 2.7 Update tool/schema/context regression tests from 19 to 20 canonical tools and verify pending/rejected candidates never enter context.

## 3. Review API

- [x] 3.1 Add typed request/response handling for candidate listing and approve/reject review.
- [x] 3.2 Protect listing with read access and review mutations with admin/write access.
- [x] 3.3 Return appropriate not-found, validation, and conflict errors without leaking candidate content.
- [x] 3.4 Return a sanitized structured review Trace event for the workbench TraceStore.
- [x] 3.5 Add API tests for authorization, filtering, approval, rejection, idempotency, and conflicts.

## 4. Workbench Review UI

- [x] 4.1 Add governed-learning TypeScript types and authenticated HTTP service functions.
- [x] 4.2 Add a Pinia learning store with status filters, loading/error state, reload, approve, and reject actions.
- [x] 4.3 Add a workbench learning-review navigation item and dedicated review view without another WebSocket.
- [x] 4.4 Render bounded candidate details, quiet empty/loading/error states, and status-aware icon controls.
- [x] 4.5 Add sanitized successful review events to TraceStore and preserve pending UI state on failed reviews.
- [x] 4.6 Add frontend service/store/component tests and pass typecheck, lint, formatting, and renderer build.

## 5. Verification

- [x] 5.1 Run Python compilation, the complete backend test suite, and strict OpenSpec validation.
- [x] 5.2 Run end-to-end acceptance for propose-pending, approve-next-turn-active, reject-never-active, duplicate, sensitive-content, and feature-disabled flows.
- [x] 5.3 Start the API server, verify authenticated health and learning endpoints, and stop it normally.
- [x] 5.4 Record validation results, privacy checks, rollback instructions, and known limitations without starting phase three.
