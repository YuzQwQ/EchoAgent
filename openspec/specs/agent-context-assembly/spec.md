# Agent Context Assembly

## Purpose

Define a side-effect-free context assembly boundary with explicit semantic sources, compatible message ordering, sanitized diagnostics, and a controlled rollout path.

## Requirements

### Requirement: Context assembly is an independent component
The system SHALL assemble model messages through a component that is independent from LLM invocation, tool execution, natural-language intent detection, and persistent writes.

#### Scenario: Assembling a normal chat context
- **WHEN** the component receives session messages, approved memory prompts, policy prompts, and optional knowledge content
- **THEN** it returns model messages without calling an LLM, executing a tool, searching a source, or changing persistent state

### Requirement: Context sources have explicit semantic roles
The system SHALL classify assembled context as session, memory, knowledge, skill, or policy content and SHALL keep those source roles distinguishable in diagnostics.

#### Scenario: Vault or RAG content is assembled
- **WHEN** previously retrieved external content is provided to the assembler
- **THEN** it is classified as knowledge and is not automatically persisted as memory or skill

#### Scenario: No skill is active
- **WHEN** phase one assembles context without an approved skill source
- **THEN** the skill source remains empty and the system does not generate or activate a skill automatically

### Requirement: New assembly preserves existing model behavior
The phase-one assembler SHALL preserve the role, content, and ordering semantics of the existing context path for equivalent inputs.

#### Scenario: Comparing legacy and new assembly
- **WHEN** both paths receive the same memory state, user message, policy prompts, and knowledge content
- **THEN** characterization tests show behaviorally equivalent message roles, content, and ordering

#### Scenario: Tool loop consumes assembled context
- **WHEN** the new assembler output is passed to the existing tool loop
- **THEN** standard tool calls, tool errors, natural post-tool replies, and maximum-round handling remain unchanged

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

### Requirement: Context assembly has a controlled rollout path
The system SHALL provide a temporary internal switch between legacy and new context assembly during phase-one deployment.

#### Scenario: New assembly fails validation
- **WHEN** regression or manual validation detects changed behavior
- **THEN** the runtime can return to the legacy assembly path without migrating or rewriting user history

#### Scenario: New assembly becomes default
- **WHEN** characterization, unit, integration, and manual acceptance checks pass
- **THEN** the new assembler can become the default while retaining the temporary rollback path for one release cycle
