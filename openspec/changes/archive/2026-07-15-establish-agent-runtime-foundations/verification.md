# Phase One Verification

## Baseline

- Date: 2026-07-14
- Command: `.venv\Scripts\python.exe -m unittest discover -s tests`
- Result before runtime implementation: 72 tests passed, 1 skipped, 0 failed.
- Scope note: the baseline predates capability metadata, compatibility policy, and ContextAssembler production changes.

## Deployment Waves

- Wave 0: complete; characterization suite added and 75 tests pass (1 skipped).
- Wave 1: complete; 19 canonical tools have explicit metadata and 78 tests pass (1 skipped).
- Wave 2: complete; compatibility policy and sanitized policy Trace added and 82 tests pass (1 skipped).
- Wave 3: complete under legacy default; ContextAssembler parity and diagnostics added and 86 tests pass (1 skipped).
- Wave 4: complete; the new assembler is the default and the legacy path remains available.

## Final Verification

- Python compilation: passed for config, API server, Agent, context assembly, memory, tool registry/policy, all tool modules, and affected tests.
- Backend tests: 86 passed, 1 skipped, 0 failed with the new assembler as the default.
- Targeted capability acceptance: ordinary chat, create/write/read/append text, natural post-tool reply, Vault search then read, Firecrawl tool loop, and screenshot-to-vision observation passed.
- Trace privacy: policy/context tests confirm that new events contain classification, counts, and size metadata without complete arguments, user input, memory, knowledge content, credentials, or binary/base64 payloads.
- Frontend compatibility: TraceStore accepts arbitrary structured trace events; 5 frontend tests passed and `vue-tsc --noEmit` passed.
- Runtime smoke test: the API server started on port 18000 and authenticated `/health` returned HTTP 200 with status `ok`; the test server was then stopped normally.
- Rollback smoke test: setting `ECHO_CONTEXT_ASSEMBLY_MODE=legacy` selects the legacy path without changing user history.

## Known Limitations

- Capability policy is audit-only in phase one. It records future confirmation intent but does not block execution.
- Context token estimates use a bounded character-based approximation and never trigger truncation or compression.
- The legacy context path remains temporarily and should be removed only after one stable release cycle.
- Skill remains an empty source type; there is no skill persistence, autonomous learning, or review UI in this phase.
- Tool Search, session retrieval, high-risk approval enforcement, checkpoints, subagents, and background jobs remain future independent changes.

## Phase Boundary

Phase one is complete on its own terms. Phase two does not start automatically and requires a separate OpenSpec proposal and explicit user approval.

## Rollback

- No runtime migration has been performed.
- Set `ECHO_CONTEXT_ASSEMBLY_MODE=legacy` before startup to restore the previous context ordering path.
- No Git commit or tag is part of this change unless explicitly requested.
