## ADDED Requirements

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
The system SHALL evaluate a registered tool against its metadata and runtime mode before execution and SHALL return a structured policy decision.

#### Scenario: Evaluating a tool in compatibility mode
- **WHEN** a registered tool call is evaluated during phase one
- **THEN** the policy decision allows execution and records its risk, access, runtime mode, and future confirmation intent

#### Scenario: Evaluating an unknown tool
- **WHEN** the model requests a name that is not in the canonical ToolRegistry
- **THEN** the existing unknown-tool error is returned without alias mapping or policy-based name guessing

### Requirement: Phase-one policy does not change tool outcomes
The phase-one compatibility policy SHALL NOT block, rewrite, retry, or synthesize any registered tool call.

#### Scenario: Tool declares confirmation intent
- **WHEN** registered tool metadata declares that future confirmation is required
- **THEN** phase one emits an audit decision but executes the tool through the existing validation and executor path

#### Scenario: Tool arguments are invalid
- **WHEN** a registered tool call contains invalid JSON or missing required arguments
- **THEN** the existing tool error is returned to the model and the policy layer does not repair the arguments

### Requirement: Capability policy is observable without leaking payloads
The system SHALL emit a sanitized capability policy Trace event that identifies the tool, decision, risk, toolset, and runtime mode without including complete arguments or sensitive content.

#### Scenario: Policy Trace is emitted
- **WHEN** a registered tool call reaches policy evaluation with an event sink
- **THEN** the event sink receives a capability policy event with classification and decision fields but no complete file, clipboard, Vault, web, image, audio, credential, or user-input payload

