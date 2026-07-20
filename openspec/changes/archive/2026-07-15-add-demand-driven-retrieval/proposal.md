## Why

Echo now has 20 canonical tools, multiple long-lived context sources, and governed Memory/Skill data, but every tool schema and every approved Skill is still offered eagerly while older conversation detail is discarded into a coarse summary. Phase three introduces explicit, bounded discovery and retrieval so capability growth no longer causes unbounded model context growth.

## What Changes

- Add canonical `search_tools` as the model-controlled entry for discovering relevant canonical tools; discovered schemas become available only in later standard tool-call rounds.
- Add a configuration-controlled full-catalog fallback so discovery can be disabled without changing tool executors or conversation data.
- Add canonical read-only `search_conversation_history` over bounded current and archived messages, with source indices and snippets rather than automatic natural-language retrieval.
- Preserve messages removed by rolling summary in a bounded local archive so later explicit retrieval remains possible.
- Add canonical `search_approved_learning` for bounded lookup of approved Memory/Skill content; approved Skill changes from eager injection to on-demand retrieval while approved Memory remains bounded context.
- Enforce the configured context budget through deterministic whole-message trimming, preserving the base system prompt, current user turn, policy messages, and tool-protocol validity.
- Emit sanitized discovery, retrieval, and compression Trace events containing counts, identifiers, scores, and sizes but not complete conversation or learning content.
- Keep standard tool calls as the only execution entrance; do not add keyword triggers, backend intent guessing, aliases, semantic vector indexing, extra reflection calls, or sub-agents.

## Capabilities

### New Capabilities

- `demand-driven-tool-discovery`: Defines compact initial tool exposure, explicit canonical discovery, schema expansion, fallback behavior, and discovery diagnostics.
- `conversation-retrieval`: Defines bounded archival and explicit read-only retrieval of prior conversation messages.

### Modified Capabilities

- `agent-context-assembly`: Changes context budgeting from diagnostics-only to deterministic bounded trimming with protected messages and sanitized compression diagnostics.
- `governed-learning`: Changes approved Skill activation from eager context injection to explicit bounded retrieval while retaining approval and privacy guarantees.

## Impact

- Backend changes affect `config.py`, `core/tools/base.py`, `core/tools/`, `core/memory.py`, `core/context_assembly.py`, and `core/agent.py`.
- The canonical tool catalog grows from 20 to 23 tools without renaming or changing existing executor schemas.
- Conversation JSON gains a backward-compatible bounded archived-message field; existing histories require no destructive migration.
- No frontend protocol change or new third-party dependency is required; the current Trace workbench can display the new structured events.
- Phase four confirmation enforcement and phase five sub-agents/background tasks remain out of scope.
