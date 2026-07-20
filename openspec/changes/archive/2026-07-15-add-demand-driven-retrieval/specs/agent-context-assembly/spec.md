## MODIFIED Requirements

### Requirement: Context diagnostics are bounded and sanitized
The assembler SHALL enforce the configured context budget in trim mode and SHALL produce diagnostics containing source counts, approximate sizes, compression status, removed counts, budget status, and assembly mode without exposing complete context content.

#### Scenario: Context exceeds the enforced budget
- **WHEN** removable assembled content exceeds the configured budget in trim mode
- **THEN** the assembler removes whole messages by deterministic priority, preserves protected messages, and records the removed counts and sizes

#### Scenario: Protected content exceeds the budget
- **WHEN** the base system prompt, current user turn, and policy content alone exceed the configured budget
- **THEN** protected content is preserved and diagnostics report `over_budget=true` without truncating it

#### Scenario: Context remains under budget
- **WHEN** assembled content is already within the configured budget
- **THEN** message roles, content, and ordering remain unchanged and diagnostics report no compression

#### Scenario: Diagnostics are sent to Trace
- **WHEN** an event sink receives context assembly or compression diagnostics
- **THEN** the event contains only bounded counts, sizes, modes, and source metadata and excludes complete user input, memory entries, knowledge documents, credentials, base64, images, and audio
