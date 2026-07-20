## 1. Configuration And Characterization

- [x] 1.1 Add validated configuration for discovery mode, result limits, history archive/search limits, approved Skill mode, and context compression mode.
- [x] 1.2 Record the existing 20 canonical schema signatures, tool-loop behavior, history normalization, and under-budget context ordering in regression tests.
- [x] 1.3 Run Python compilation and the complete backend suite as a phase-three baseline.

## 2. Demand-Driven Tool Discovery

- [x] 2.1 Add deterministic bounded catalog search to ToolRegistry using canonical names, descriptions, and metadata.
- [x] 2.2 Add canonical `search_tools` with explicit metadata, strict schema, bounded structured results, and no executor side effects.
- [x] 2.3 Register discovery and implement compact initial schema exposure with per-loop schema expansion.
- [x] 2.4 Reject hidden registered tools with `tool_not_discovered` while retaining existing unknown-tool and invalid-argument behavior.
- [x] 2.5 Add full-catalog rollback mode and sanitized discovery Trace events.
- [x] 2.6 Add tests for ranking, empty matches, standard-call-only behavior, later-round expansion, hidden-tool rejection, accumulation, round limits, and full fallback.

## 3. Conversation Retrieval

- [x] 3.1 Add backward-compatible bounded `archived_messages` normalization and persistence to MemoryManager.
- [x] 3.2 Archive old messages before rolling-summary removal without changing summary behavior.
- [x] 3.3 Implement bounded deterministic search across active, archived, and summary content.
- [x] 3.4 Add canonical read-only `search_conversation_history` and refresh its MemoryManager binding on workspace changes.
- [x] 3.5 Emit sanitized history-retrieval Trace metadata without queries or snippets.
- [x] 3.6 Add tests for migration, archive limits, active/archive/summary ranking, empty results, truncation, isolation, and explicit tool-call-only retrieval.

## 4. Approved Learning Retrieval

- [x] 4.1 Add bounded approved-only lexical search to LearningStore.
- [x] 4.2 Add canonical `search_approved_learning` with kind filtering and strict result limits.
- [x] 4.3 Keep approved Memory injection and switch approved Skill to on-demand retrieval in search mode.
- [x] 4.4 Add eager Skill rollback mode and refresh the search tool binding on workspace changes.
- [x] 4.5 Sanitize learning retrieval Trace and prove pending/rejected/title/content/reason/query data never leaks.
- [x] 4.6 Add tests for approved-only results, ranking, kind filters, search/eager modes, workspace isolation, and feature-disabled behavior.

## 5. Context Budget Enforcement

- [x] 5.1 Extend ContextAssembler diagnostics with original size, compression status, and removed counts by source.
- [x] 5.2 Implement deterministic whole-message trim mode with protected base system, current user, and policy messages.
- [x] 5.3 Add a bounded omission notice and preserve `over_budget=true` when protected content alone exceeds the budget.
- [x] 5.4 Integrate trim/diagnose configuration and sanitized `context_compressed` Trace events into EchoAgent.
- [x] 5.5 Add tests for under-budget parity, session-first trimming, source priority, protected overflow, immutability, notice bounds, and diagnose rollback.

## 6. Integration And Verification

- [x] 6.1 Update canonical catalog/schema tests from 20 to 23 tools without changing existing tool schemas or order.
- [x] 6.2 Run end-to-end search-tools-to-execution, history retrieval, approved Skill retrieval, and compressed-context response flows with FakeLLM.
- [x] 6.3 Regress create/read/append, Vault, Firecrawl, observation, governed learning review, natural post-tool replies, and five-round limits.
- [x] 6.4 Run Python compilation, the complete backend suite, and strict OpenSpec validation.
- [x] 6.5 Start the API, run authenticated health/chat smoke checks in discovery mode, and stop it normally.
- [x] 6.6 Record validation, Trace privacy, rollback instructions, storage limits, lexical-search limitations, and phase-four/five exclusions.
