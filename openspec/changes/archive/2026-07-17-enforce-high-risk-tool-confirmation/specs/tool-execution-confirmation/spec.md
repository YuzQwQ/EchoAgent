## ADDED Requirements

### Requirement: Protected tool calls pause before execution
The system SHALL pause the tool loop before executing a canonical tool whose policy decision requires user confirmation, and SHALL preserve the exact assistant tool call and continuation state without invoking the executor.

#### Scenario: Protected call reaches the execution boundary
- **WHEN** the model returns a discovered canonical tool call with valid arguments and metadata requiring confirmation
- **THEN** the system creates a pending confirmation and the tool executor has not run

#### Scenario: Multiple calls share one assistant response
- **WHEN** an assistant response contains multiple calls and the next call requires confirmation
- **THEN** the system pauses at that call and does not execute any later call until the pending decision is resolved

### Requirement: Approval is exact and single-use
The system SHALL bind each confirmation to the original tool call, frozen arguments, originating connection, expiration time, and one-time confirmation identifier.

#### Scenario: User approves once
- **WHEN** the originating connection approves a valid pending confirmation
- **THEN** the system executes the exact frozen canonical tool call once and resumes the preserved tool loop

#### Scenario: Confirmation is replayed
- **WHEN** a consumed confirmation identifier is submitted again
- **THEN** the system rejects the request and does not execute the tool again

#### Scenario: Another connection submits the identifier
- **WHEN** a connection other than the owner submits a pending confirmation identifier
- **THEN** the system rejects the request without consuming or executing the owner's pending call

### Requirement: Non-approval paths never execute the tool
The system SHALL NOT execute a pending tool when the user denies it, the confirmation expires, the owner disconnects, or confirmation is unavailable in the runtime mode.

#### Scenario: User denies the call
- **WHEN** the owner rejects a pending confirmation
- **THEN** the system appends an `ok=false` tool result with `confirmation_denied` and resumes the model for a natural explanation

#### Scenario: Confirmation expires
- **WHEN** the owner responds after the configured expiration time
- **THEN** the system does not execute the tool and reports `confirmation_expired`

#### Scenario: Owner disconnects
- **WHEN** the WebSocket that owns a pending confirmation closes
- **THEN** the system removes the pending state and never executes it implicitly

### Requirement: Confirmation protocol is sanitized
The system SHALL expose a dedicated WebSocket confirmation request containing only bounded, allowlisted metadata and SHALL accept only an identifier plus an explicit boolean decision.

#### Scenario: Confirmation request is sent
- **WHEN** a tool call pauses for confirmation
- **THEN** the client receives the tool name, action, risk, access, optional safe target, message, expiration, and confirmation id without complete arguments or sensitive payload content

#### Scenario: Malformed confirmation response is received
- **WHEN** a client omits the identifier or sends a non-boolean decision
- **THEN** the server returns a clear protocol error and does not execute any pending tool

### Requirement: Confirmation is available in both desktop modes
The system SHALL present the same pending confirmation through a shared root interaction surface in daily and workbench modes.

#### Scenario: User changes shell mode while confirmation is pending
- **WHEN** the user switches between daily and workbench mode before deciding
- **THEN** the pending confirmation remains visible and retains the same identifier and details

#### Scenario: User dismisses with Escape
- **WHEN** the confirmation dialog has focus and the user presses Escape
- **THEN** the client sends an explicit denial rather than silently hiding the pending request

### Requirement: Tool loop continuity is preserved after a decision
The system SHALL append the approved execution result or denied structured error to the original `role=tool` position and continue the existing bounded tool loop.

#### Scenario: Approved tool succeeds
- **WHEN** an approved tool executes successfully and the model returns final content
- **THEN** the user receives the model's natural response and long-term conversation memory stores that response rather than raw confirmation data

#### Scenario: Another protected call follows
- **WHEN** the resumed loop reaches another protected tool call
- **THEN** the system creates a new independent confirmation without reusing the previous approval

