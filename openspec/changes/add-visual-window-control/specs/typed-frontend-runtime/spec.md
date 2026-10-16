## ADDED Requirements

### Requirement: Control protocol handling is typed and centralized
The Renderer SHALL parse lease and control-session payloads through the existing AgentClient using explicit event types and SHALL ignore malformed or unknown control events with a bounded diagnostic.

#### Scenario: Receive a valid control event
- **WHEN** AgentClient receives a known lease, lifecycle, observation, action, verification, limit, or control error event
- **THEN** it emits the typed payload once to the control store without creating another socket

#### Scenario: Receive malformed control metadata
- **WHEN** required identifiers, states, action fields, bounds, or booleans are invalid
- **THEN** AgentClient does not mutate control authorization state and records a bounded diagnostic

### Requirement: Control state has a dedicated owner
The frontend SHALL keep current lease request, active session snapshot, recent bounded activity, mutation state, and connection-derived availability in one control store whose actions own pause, resume, stop, and lease decisions.

#### Scenario: Shell mode changes
- **WHEN** the user switches between daily and workbench during a pending or active control session
- **THEN** both views derive from the same control store and no state, owner, or event is duplicated

#### Scenario: Agent connection closes
- **WHEN** the owning WebSocket disconnects
- **THEN** the control store clears usable lease state, marks the session non-controllable, and never presents stale authorization as active

### Requirement: Control previews and diagnostics remain bounded
The Renderer SHALL NOT place raw screenshots, base64 frames, model prompts, unrestricted text actions, credentials, or private reasoning in TraceStore, copied logs, or persistent browser storage.

#### Scenario: Frame observation event arrives
- **WHEN** the backend reports a frame or visual decision
- **THEN** the frontend stores only bounded frame metadata, safe summary, confidence, action metadata, and optional explicitly provided preview URL governed by backend policy

#### Scenario: User copies control activity
- **WHEN** the workbench copies recent activity
- **THEN** the copied text contains readable bounded summaries and redacted action details rather than binary or sensitive payloads
