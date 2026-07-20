## MODIFIED Requirements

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

## ADDED Requirements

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

## REMOVED Requirements

### Requirement: Phase-one policy does not change tool outcomes
**Reason**: Phase four intentionally promotes confirmation metadata from audit-only information to an enforced execution boundary.

**Migration**: Use the enforcing policy by default; operators can temporarily select the explicit `compatibility` policy mode for rollback.
