## 1. Versioned Learning Data

- [x] 1.1 Extend governed learning models and schema-v2 storage with backward-compatible Skill subtype/metadata and immutable bounded visual feedback records.
- [x] 1.2 Add validated visual candidate creation, evidence lookup, approved visual Skill matching, sensitive-content checks, quotas, and atomic migration tests.
- [x] 1.3 Add independent visual-learning configuration flags and conservative feedback, rule, result, and context limits.

## 2. Visual Session Evidence

- [x] 2.1 Enrich retained session history with expected change, normalized action summaries, verification/error fields, and structured bounded recent grounding context.
- [x] 2.2 Add owner-scoped retained-cycle lookup that rejects missing, pruned, cross-owner, and malformed session/cycle references.
- [x] 2.3 Add tests proving successful prior pointer actions reach the next grounding request without frames, raw prompts, or private reasoning.

## 3. Canonical Feedback And Draft Tools

- [x] 3.1 Implement chat-only canonical `record_visual_feedback` with strict arguments, owner binding, sanitized evidence snapshots, and no implicit activation.
- [x] 3.2 Implement chat-only canonical `propose_visual_skill_candidate` with validated scope, task cues, rules, evidence references, optional lineage, and pending-only creation.
- [x] 3.3 Register and describe both tools only when governed visual learning is enabled; add tool schema, standard-call-only, error, and sanitized Trace tests.

## 4. Approved Skill Retrieval And Grounding

- [x] 4.1 Select a bounded relevant approved visual Skill set at session preparation and freeze its ids/guidance into the lease request and session snapshot.
- [x] 4.2 Inject frozen approved guidance into visual grounding as advisory data while preserving current allowlists, confidence gates, policy, execution, and verification.
- [x] 4.3 Add tests for matching, unrelated/pending/rejected exclusion, context budgets, frozen selection, conflicting guidance, and disabled rollback behavior.

## 5. Workbench Teaching And Review

- [x] 5.1 Extend learning API and frontend types/store for compatible visual Skill metadata and evidence summaries.
- [x] 5.2 Add typed visual Skill review presentation for scope, task cues, rules, evidence, and lineage without raw JSON or screenshots.
- [x] 5.3 Add retained-cycle feedback controls to the window-control activity UI with explicit verdict, label, correction, loading, success, and typed error states.
- [x] 5.4 Add frontend tests for general-candidate compatibility, visual review rendering, exact cycle submission, and stale-cycle failure behavior.

## 6. Verification And Development Acceptance

- [x] 6.1 Run Python compilation and the full backend suite, including schema-v1 migration, owner isolation, disabled mode, and visual grounding tests.
- [x] 6.2 Run frontend typecheck, lint, formatting, unit tests, renderer build, and focused Electron smoke coverage.
- [ ] 6.3 Run a manual bounded teaching loop: record a correction, approve the generated visual Skill, start a fresh session, and verify selected guidance is observable and permission-neutral.
- [x] 6.4 Document development configuration, storage/privacy boundaries, rollback, known text-only limitations, and later visual-sample work without enabling the feature by default.
