## Context

Echo currently registers 20 canonical tools and sends every schema to the model on each tool-decision request. `ContextAssembler` measures context size but never reduces it. `MemoryManager` keeps only recent messages in active context and rolling summarization removes old message pairs, so exact older details cannot be retrieved later. Governed learning eagerly injects every approved Skill within a fixed cap.

The phase-one metadata catalog and ContextAssembler provide the boundaries needed to improve this without replacing the Agent runtime. Phase three must retain standard tool calls as the only execution entrance and must not infer intent from user keywords.

## Goals / Non-Goals

**Goals:**

- Make tool schemas discoverable on demand through an explicit canonical tool call.
- Preserve a bounded searchable archive of messages removed from active history.
- Let the model explicitly retrieve relevant conversation and approved learning content.
- Enforce context size with deterministic, side-effect-free whole-message trimming.
- Preserve existing executors, canonical names, tool loop semantics, and a configuration rollback path.
- Keep Trace useful while excluding retrieved content and user history.

**Non-Goals:**

- No keyword or sentence-pattern intent routing.
- No alias mapping, DSML parsing, unknown-tool repair, or backend-generated tool calls.
- No embeddings, vector database, semantic reranker, extra reflection LLM request, or cloud history service.
- No phase-four confirmation enforcement, checkpoints, or rollback of external actions.
- No sub-agents, cron, background tasks, or frontend protocol changes.

## Decisions

### 1. Tool discovery is itself a canonical tool

Add `search_tools(query, limit)` to `ToolRegistry`. In discovery mode, the first model request receives only this schema. A successful search returns compact catalog matches; the Agent adds those exact registered schemas to subsequent rounds in the same tool loop. Exposed schemas accumulate for that loop only.

The backend never searches from raw user text and never executes a registered tool that was not exposed in the current discovery session. Calling a hidden or unknown name produces a structured tool error and asks the model to use `search_tools`.

Alternative considered: deterministic preselection from user input. Rejected because it would recreate backend natural-language intent routing. Alternative considered: a second LLM classifier. Rejected because it adds latency, cost, and another failure path.

`ECHO_TOOL_DISCOVERY_MODE=full` restores the current full-schema behavior. Discovery mode is the new default after parity tests pass.

### 2. Catalog search uses transparent lexical scoring

`ToolRegistry.search_catalog` scores normalized query terms against canonical name, description, and metadata. Exact canonical-name matches rank first, followed by name-token and description matches. Results are deterministic, bounded, and explainable. Search never returns aliases or invents schemas.

This is intentionally simpler than embeddings because the catalog is small and metadata is already curated. A later phase can replace ranking behind the same interface if measurements justify it.

### 3. Conversation retrieval is explicit and read-only

Add `search_conversation_history(query, limit)`. `MemoryManager` searches the current session messages, bounded archived messages, and the rolling summary using phrase/token scoring. Results contain a stable source reference, role, bounded snippet, score, and timestamp when available.

Messages removed for rolling summarization are appended to `archived_messages` in the same workspace conversation JSON before removal. The archive has a configurable maximum and drops the oldest entries when full. Existing files normalize the missing field to an empty list. Existing already-summarized text cannot be reconstructed; the current summary remains searchable as a coarse fallback.

The tool does not write history, start another session, search other workspaces, or return complete files.

### 4. Approved Skill is retrieved instead of eagerly injected

Add `search_approved_learning(query, kind, limit)`, restricted to approved candidates. Approved Memory remains bounded and eagerly available because it represents stable user facts/preferences. Approved Skill is omitted from ordinary context when `ECHO_APPROVED_SKILL_MODE=search`; the model discovers and calls the retrieval tool when a workflow is relevant.

`ECHO_APPROVED_SKILL_MODE=eager` restores phase-two behavior without changing stored candidates. Pending and rejected candidates remain inaccessible to both context and retrieval.

### 5. Context compression is deterministic and whole-message based

`ContextAssembler` gains trim mode. It first assembles typed sources, then removes whole messages until the configured character budget is met. Removal priority is oldest non-system session turns, then optional memory, skill, and knowledge messages. The base system message, current user turn, and policy messages are protected. If protected content alone exceeds the budget, it is preserved and diagnostics remain `over_budget=true`.

When messages are removed, the assembler inserts a short system notice stating only how many older items were omitted and that explicit history retrieval is available. It never uses an LLM, mutates persistence, truncates tool protocol messages, or summarizes content itself.

`ECHO_CONTEXT_COMPRESSION_MODE=diagnose` preserves phase-one diagnostics-only behavior. The legacy assembly switch remains available until a stable release has exercised trim mode; it is not removed in this change.

### 6. Trace records decisions, not retrieved text

New events report discovery mode, exposed tool names/counts, retrieval result IDs/counts, archive size, compression counts, original size, and final size. Conversation snippets, approved learning content, complete catalog descriptions, tool arguments, credentials, and raw context remain excluded.

## Migration Plan

1. Add configuration and characterize the existing 20-tool/full-context path.
2. Add registry search and the discovery tool under full-catalog default; verify exact existing schemas remain unchanged.
3. Add conversation archival/search and approved-learning search tools with isolated tests.
4. Add deterministic ContextAssembler trim mode and parity tests for under-budget contexts.
5. Switch discovery and compression defaults after full backend regression and runtime smoke tests.
6. Verify create/read/append, Vault, Firecrawl, observation, governed learning, and natural post-tool replies through search-first tool loops.

Rollback uses `ECHO_TOOL_DISCOVERY_MODE=full`, `ECHO_CONTEXT_COMPRESSION_MODE=diagnose`, and `ECHO_APPROVED_SKILL_MODE=eager`. No data migration or deletion is required. Archived messages are an additive field and may remain unused during rollback.

## Risks / Trade-offs

- [The model answers instead of searching for a required tool] -> Strengthen the tool-selection prompt and keep a full-catalog rollback mode; do not add keyword routing.
- [Lexical search misses a conceptual synonym] -> Curate canonical descriptions and return multiple bounded matches; measure misses before adding semantic retrieval.
- [Search consumes one tool-loop round] -> Keep the five-round cap and allow one search result to expose several tools.
- [Compression removes useful old detail] -> Preserve the rolling summary and expose explicit conversation retrieval with a clear omission notice.
- [Archived history increases local storage] -> Enforce a configurable message cap and continue workspace scoping and existing file rotation.
- [Retrieved content leaks through Trace] -> Emit only references, counts, scores, roles, and sizes; add negative-content tests.

## Open Questions

- Whether semantic ranking is worthwhile should be decided from observed lexical miss rates, not introduced preemptively.
- Removal of the legacy ContextAssembler path remains contingent on one stable release using the new default.
- Cross-session retrieval remains a separate future change because this phase searches only the configured current session and its local archive.
