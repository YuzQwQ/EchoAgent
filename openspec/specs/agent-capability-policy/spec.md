# Agent Capability Policy

## Purpose

Define explicit canonical tool capability metadata and an observable policy-evaluation boundary that enforces runtime modes and one-time confirmation intent while preserving canonical schemas and an explicit compatibility rollback.

## Requirements

### Requirement: Canonical tools expose capability metadata
The system SHALL associate every registered canonical tool with structured metadata containing a toolset, risk level, access category, allowed runtime modes, and confirmation intent.

#### Scenario: Inspecting a registered tool
- **WHEN** the runtime queries metadata for any registered canonical tool
- **THEN** the system returns complete metadata using validated values rather than inferring properties from the tool name

#### Scenario: Registering incomplete metadata
- **WHEN** a tool is registered without metadata required by the capability catalog
- **THEN** registration or validation fails with a clear development-time error

### Requirement: Tool schemas remain behaviorally compatible
The system SHALL preserve the canonical tool names, model-visible schemas, registration order, and executor behavior while adding capability metadata.

#### Scenario: Building schemas after metadata migration
- **WHEN** the Agent builds the model-visible tools array
- **THEN** it contains the same canonical tools in the same order with behaviorally equivalent schemas as before the migration

### Requirement: Policy evaluation is separate from execution
The system SHALL evaluate a registered tool against its metadata and runtime mode before execution and SHALL return a structured policy decision that the tool loop enforces without changing canonical names or repairing arguments.

#### Scenario: Evaluating a tool in enforcing mode
- **WHEN** a registered tool call is evaluated in the default enforcing policy
- **THEN** the policy decision records risk, access, runtime mode, confirmation intent, and whether execution may proceed immediately

#### Scenario: Evaluating an unknown tool
- **WHEN** the model requests a name that is not in the canonical ToolRegistry
- **THEN** the existing unknown-tool error is returned without alias mapping or policy-based name guessing

### Requirement: Capability policy is observable without leaking payloads
The system SHALL emit sanitized capability and confirmation Trace events that identify the tool, decision, risk, toolset, runtime mode, and confirmation lifecycle without including complete arguments or sensitive content.

#### Scenario: Policy Trace is emitted
- **WHEN** a registered tool call reaches policy evaluation with an event sink
- **THEN** the event sink receives a capability policy event with classification and decision fields but no complete file, clipboard, Vault, web, image, audio, credential, or user-input payload

#### Scenario: Confirmation lifecycle Trace is emitted
- **WHEN** a protected tool requests or resolves confirmation
- **THEN** Trace identifies the confirmation outcome using bounded metadata without exposing the confirmation id, raw arguments, or content

### Requirement: Enforcing policy gates protected tools
The default policy SHALL require an explicit one-time confirmation before a registered tool declaring `requires_confirmation` can execute.

#### Scenario: Tool declares confirmation intent
- **WHEN** valid arguments for a registered tool declaring confirmation intent reach the execution boundary
- **THEN** the policy blocks immediate execution and requests confirmation

#### Scenario: Tool does not require confirmation
- **WHEN** a registered tool is allowed in the runtime mode and does not declare confirmation intent
- **THEN** the policy allows the existing validation and executor path to continue without a prompt

#### Scenario: Runtime mode is not declared
- **WHEN** a registered tool is requested in a runtime mode absent from its metadata
- **THEN** the policy denies execution and the tool loop returns a structured runtime-mode error

### Requirement: Compatibility rollback remains explicit
The system SHALL provide an explicit configuration mode that restores audit-only compatibility behavior without changing tool metadata or schemas.

#### Scenario: Operator enables compatibility mode
- **WHEN** the configured policy mode is `compatibility`
- **THEN** registered tool calls retain the prior audit-only execution behavior and Trace identifies compatibility mode

### Requirement: Background Agents receive a mode-filtered registry
The system SHALL register and expose to a background Agent only canonical tools whose metadata explicitly includes `background`, while preserving the complete existing chat registry and schema order.

#### Scenario: Background registry is built
- **WHEN** an Agent is initialized in background mode
- **THEN** every registered tool declares `background` and chat-only tools are absent from both schemas and Tool Search results

#### Scenario: Chat registry is built
- **WHEN** the normal Agent is initialized in chat mode
- **THEN** its canonical tool names, schemas, order, and executor behavior remain unchanged

### Requirement: Phase-5A background capabilities are read-only
The phase-5A production background registry SHALL contain only explicitly selected read or external-read capabilities, with sensitive reads retaining confirmation intent.

#### Scenario: Background Agent searches knowledge
- **WHEN** it needs approved Vault, web, local text, time, or approved-learning information
- **THEN** it can discover and invoke the corresponding canonical read tool

#### Scenario: Background Agent attempts a write or control action
- **WHEN** it seeks file write, clipboard write, screenshot, observation, learning mutation, TTS, or system control capability
- **THEN** no such schema is registered or discoverable in the background registry
