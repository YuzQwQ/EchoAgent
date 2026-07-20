## MODIFIED Requirements

### Requirement: Approval is exact and single-use
The system SHALL bind each confirmation to the original tool call, frozen arguments, originating execution owner, expiration time, and one-time confirmation identifier.

#### Scenario: User approves once
- **WHEN** the authorized owner channel approves a valid pending confirmation
- **THEN** the system executes the exact frozen canonical tool call once and resumes the preserved tool loop

#### Scenario: Confirmation is replayed
- **WHEN** a consumed confirmation identifier is submitted again
- **THEN** the system rejects the request and does not execute the tool again

#### Scenario: Another owner submits the identifier
- **WHEN** a connection or task other than the owner submits a pending confirmation identifier
- **THEN** the system rejects the request without consuming or executing the owner's pending call

## ADDED Requirements

### Requirement: Background tasks surface and resume protected reads
The system SHALL place a background task in `waiting_confirmation` when its isolated Agent requests a protected background tool and SHALL resume only through the task's authorized confirmation operation.

#### Scenario: Task requests a protected read
- **WHEN** a running task reaches a confirmation-required background tool
- **THEN** its public snapshot contains bounded confirmation metadata and no executor has run

#### Scenario: Task confirmation is approved
- **WHEN** an authorized client submits the matching task id and confirmation id with approval
- **THEN** the task resumes the frozen call exactly once and transitions to running or another valid subsequent state

