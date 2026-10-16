## ADDED Requirements

### Requirement: Scoped control leases are explicit policy inputs
The policy boundary SHALL evaluate an optional control lease using validated owner, runtime mode, exact target identity, action allowlist, key/button allowlist, expiration, remaining counts, and revocation state rather than inferring authorization from conversation text or tool arguments.

#### Scenario: Lease scope fully matches
- **WHEN** a protected desktop-input action matches every frozen lease field and server-side limit
- **THEN** the policy decision records the lease match and may authorize execution without another one-time prompt

#### Scenario: Lease scope partially matches
- **WHEN** owner, runtime mode, target, action, key, button, duration, count, expiration, or revocation state does not match
- **THEN** the lease provides no authorization and the policy denies continuous execution without widening or repairing the scope

### Requirement: Compatibility and non-chat modes never bypass control safety
Desktop-input and visual-control capabilities SHALL remain denied in observer/background modes and SHALL require enforcing lease or one-time confirmation semantics even when general policy compatibility mode is configured.

#### Scenario: Compatibility mode is enabled
- **WHEN** a visual-control or desktop-input action reaches policy evaluation
- **THEN** compatibility mode does not convert it into an audit-only unconfirmed execution

#### Scenario: Background task receives a lease identifier
- **WHEN** a task or observer context attempts to present a chat control lease
- **THEN** policy rejects the runtime mode and does not expose or execute the control capability

### Requirement: Planned real-world actions use the current standard tool response
The tool-selection contract SHALL tell the model that its current response is the only decision opportunity for the chat turn and SHALL require a standard tool call in that response whenever it decides that a real observation or action is needed. The backend SHALL NOT infer or execute an action from assistant prose.

#### Scenario: Model decides a follow-up needs another visual action
- **WHEN** a user clearly continues a previously completed visual operation and the model decides it needs to inspect or act on the target again
- **THEN** the model starts a fresh discovery and proposal chain in the current response instead of returning prose that merely announces a future inspection or action

#### Scenario: Model returns ordinary text without a tool call
- **WHEN** the model returns no standard tool call
- **THEN** the backend returns that text without executing a tool, and the text must not claim or promise an unperformed real-world operation

### Requirement: Tool discovery remains available within one foreground connection
In demand-driven discovery mode, the agent SHALL retain a bounded set of canonical tool schemas successfully returned by `search_tools` for the lifetime of the owning foreground WebSocket connection. The cache SHALL contain names only, SHALL NOT retain arguments, proposals, confirmations, or authorization, and SHALL be cleared when that connection ends.

#### Scenario: Same connection continues a visual operation
- **WHEN** a foreground connection previously discovered the visual proposal tool and sends another chat turn
- **THEN** the next model decision receives the cached proposal schema directly and does not need to rediscover it before issuing a new standard tool call

#### Scenario: Another connection or disconnected owner sends a turn
- **WHEN** the owner differs or the original foreground connection has ended
- **THEN** its discovered schema cache is unavailable and demand-driven discovery starts from the ordinary base schemas

## MODIFIED Requirements

### Requirement: Enforcing policy gates protected tools
The default policy SHALL require an explicit one-time confirmation before a registered tool declaring `requires_confirmation` can execute, except that a desktop-input action MAY execute without another prompt only when an enforcing policy decision proves that the exact action is fully covered by a live scoped control lease.

#### Scenario: Tool declares confirmation intent
- **WHEN** valid arguments for a registered protected tool reach the execution boundary without a matching control lease
- **THEN** the policy blocks immediate execution and requests confirmation

#### Scenario: Protected control action has a valid lease
- **WHEN** a canonical desktop-input action is allowed in chat mode and fully matches the live owner/target/action lease
- **THEN** policy allows that exact bounded action to continue while consuming the applicable lease limits

#### Scenario: Lease is invalid or unrelated
- **WHEN** a protected call is not a desktop-input action or any lease field fails to match
- **THEN** policy does not reuse the lease and requires the ordinary one-time confirmation or denies execution

#### Scenario: Tool does not require confirmation
- **WHEN** a registered tool is allowed in the runtime mode and does not declare confirmation intent
- **THEN** the policy allows the existing validation and executor path to continue without a prompt

#### Scenario: Runtime mode is not declared
- **WHEN** a registered tool is requested in a runtime mode absent from its metadata
- **THEN** the policy denies execution and the tool loop returns a structured runtime-mode error
