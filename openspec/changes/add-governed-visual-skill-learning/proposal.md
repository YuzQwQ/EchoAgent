## Why

Echo's visual controller can execute and verify bounded actions, but it cannot turn a user's correction about a visual mistake into reusable guidance for a later session. Repeatedly hard-coding application-specific recognition rules will not scale, while unreviewed self-modification would make visual control less predictable and harder to audit.

## What Changes

- Add a governed visual-feedback path that binds an explicit user correction to one recorded visual-control session cycle without parsing natural-language intent in the backend.
- Preserve richer bounded cycle history, including normalized actions and verified outcomes, so later decisions can avoid known repeated actions.
- Add structured text-only visual Skill drafts with target scope, task cues, rules, evidence references, version lineage, and review status.
- Reuse authorized human review before any visual Skill may influence grounding; pending and rejected material remains inactive.
- Retrieve only relevant approved visual Skills when a visual-control session starts and inject bounded guidance into grounding without changing the current Lease, action grammar, or confirmation policy.
- Extend the workbench learning review surface to distinguish visual Skills, show their scope and evidence, and approve or reject them.
- Emit sanitized feedback, draft, retrieval, and usage events without screenshots, full user messages, private reasoning, or credentials.
- Keep Phase 1 text-only: no screenshot persistence, classifier training, automatic rule activation, or autonomous permission changes.

## Capabilities

### New Capabilities
- `governed-visual-learning`: Records explicit user feedback against bounded control cycles, produces structured text-only visual Skill drafts, activates only reviewed versions, and supplies relevant approved guidance to visual grounding.

### Modified Capabilities
- `governed-learning`: Extends the governed candidate model and retrieval boundary with typed visual Skill metadata while preserving pending/rejected isolation, authorization, bounded storage, and rollback behavior.
- `workbench-learning-review`: Adds readable visual Skill scope, evidence, lineage, and review presentation without exposing raw frames or sensitive payloads.

## Impact

- Backend: `core/learning`, visual-control session history and grounding, canonical learning tools, configuration, APIs, and sanitized events.
- Frontend: learning types/store/review UI and visual-control activity feedback actions.
- Storage: a schema-versioned extension under the existing workspace-scoped learning directory; no raw screenshots are stored in Phase 1.
- Compatibility: existing Memory and Skill candidates remain readable, existing visual-control safety boundaries remain authoritative, and visual learning can be disabled independently.
