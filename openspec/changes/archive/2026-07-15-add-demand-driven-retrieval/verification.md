# Phase Three Verification

Date: 2026-07-15

## Baseline

- Python compilation passed before runtime changes.
- Complete backend baseline passed: 109 tests, with 1 environment-dependent test skipped.
- The baseline catalog contained 20 canonical tools and ContextAssembler was diagnostics-only.

## Final Automated Validation

- Python compilation passed for configuration, Agent, memory, retrieval, context assembly, learning, tool registry, retrieval tools, API, and affected tests.
- Complete backend suite passed: 129 tests, with 1 environment-dependent test skipped.
- Third-stage focused suites passed for discovery, conversation retrieval, governed learning retrieval, capability metadata, and context assembly.
- Existing create/read/append, Vault, Firecrawl, observation, governed learning review, natural post-tool response, unknown-tool, invalid-argument, and five-round tests remain green.
- `openspec validate add-demand-driven-retrieval --strict` passed.
- `git diff --check` passed; only configured line-ending notices were reported.

## Acceptance Coverage

- Discovery mode exposes only `search_tools` on the first model decision.
- A standard search call returns exact registered candidates and expands those schemas only on later rounds.
- Hidden registered tools return `tool_not_discovered` and are not executed; unknown tools remain `unknown_tool`.
- Multiple searches accumulate schemas within one loop and still stop at five rounds.
- Full mode restores the complete canonical catalog without a discovery gate.
- Messages removed for rolling summary are persisted in a bounded archive before summary generation.
- Conversation search ranks active, archived, and summary content, excludes the current user request, truncates long snippets, and remains workspace/session scoped.
- Approved-learning search returns only approved candidates and respects Memory/Skill filters.
- Approved Memory remains bounded context; approved Skill is absent from ordinary context in search mode and returns only through explicit retrieval.
- Under-budget context is unchanged. Over-budget trim removes complete older turns first, preserves the base system/current user/policy messages, and emits an omission notice.
- Protected content that cannot fit is retained with `over_budget=true` rather than silently truncated.

## Runtime Smoke Test

- Started the real FastAPI application on a temporary loopback port with a temporary workspace and a local FakeLLM.
- Verified an unauthenticated health request was rejected.
- Verified authenticated `/health` returned HTTP 200 with status `ok`.
- Issued an authenticated one-time WebSocket ticket and opened `/ws/chat`.
- Verified the real chat route exposed only `search_tools` in discovery mode and returned the expected local reply.
- Stopped the temporary API server normally after the check. No external model request or real conversation write was performed.

## Trace Privacy

- `search_tools` arguments and catalog descriptions are excluded from Trace; discovery events contain canonical names and counts only.
- Conversation queries, snippets, summaries, and message bodies are excluded; events contain source references, roles, and scores only.
- Approved-learning queries, titles, content, and reasons are excluded; events contain approved identifiers, kinds, and scores only.
- Compression events contain original/final sizes and removed counts, never removed message content.
- Existing secret/base64 sanitization remains active.

## Rollback

- Set `ECHO_TOOL_DISCOVERY_MODE=full` to restore full schema exposure.
- Set `ECHO_CONTEXT_COMPRESSION_MODE=diagnose` to keep all assembled messages and return to diagnostics-only budgeting.
- Set `ECHO_APPROVED_SKILL_MODE=eager` to restore bounded eager approved-Skill injection.
- The legacy `ECHO_CONTEXT_ASSEMBLY_MODE=legacy` path remains available until one stable release exercises the new mode.
- Rollback does not delete candidate data, archived messages, summaries, or conversation history.

## Limits And Known Trade-offs

- Catalog, conversation, and learning ranking are lexical and deterministic; conceptual synonyms can still miss until discovery metadata is curated.
- Discovery normally consumes one of the five tool-loop rounds.
- Default bounds are 8 discovery results, 8 conversation results, 5 approved-learning results, 500 archived messages, and configured bounded snippets; environment values are clamped to hard maxima.
- Messages summarized before this phase cannot be reconstructed; only the existing summary is searchable for that older period.
- Retrieval searches only the configured current session and its archive, not rotated files, other sessions, other workspaces, or cloud history.
- Whole-message compression can omit a relevant optional source; explicit retrieval is the recovery path.
- Tool Search does not execute matches, repair names, infer intent from user text, or add aliases.
- High-risk confirmation enforcement, checkpoints, sub-agents, scheduled jobs, and background tasks remain phase-four/five work.
