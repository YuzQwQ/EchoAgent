## ADDED Requirements

### Requirement: Phase 1 supports one confirmed visual action step
The system SHALL provide a single-step control path that captures one authorized visible window, obtains one structured action proposal, requests existing exact one-time confirmation, executes at most one bounded action burst, and verifies one resulting frame.

#### Scenario: User approves a valid single step
- **WHEN** a valid action proposal reaches confirmation and the authorized owner approves the frozen action
- **THEN** exactly that burst executes once, one post-action observation is evaluated, and the user receives a natural result summary

#### Scenario: User denies or proposal is invalid
- **WHEN** confirmation is denied, expires, or the proposal fails grounding or target validation
- **THEN** no input executes and no continuous session is created implicitly

### Requirement: Continuous control requires a live scoped lease
The system SHALL start repeated perception/action cycles only for an authorized foreground chat owner with an unexpired control lease matching the exact target and all requested actions.

#### Scenario: Matching lease starts a session
- **WHEN** the owner has approved a lease and phase-2 control is enabled
- **THEN** the session starts with frozen target, objective, action allowlist, duration, count, cadence, and failure limits

#### Scenario: No matching lease exists
- **WHEN** continuous control is requested without a live owner/target/action match
- **THEN** the system does not start or resume the loop and requests a new explicit lease decision where available

### Requirement: Session lifecycle is bounded and owner-controlled
Each session SHALL expose one of `awaiting_confirmation`, `running`, `paused`, `stopping`, `stopped`, `completed`, or `failed`, SHALL reject invalid transitions, and SHALL remain owned by the originating foreground chat connection.

#### Scenario: Owner pauses and resumes
- **WHEN** the owner pauses a running session and later resumes before lease expiry with the same valid target
- **THEN** no actions occur while paused and the next cycle begins with a fresh capture and target validation

#### Scenario: Owner disconnects or stops
- **WHEN** the owner disconnects, requests stop, or triggers emergency stop
- **THEN** the lease is revoked first, pending work is cancelled, held input is released, and the session reaches a terminal state

### Requirement: Control loop is sequential and verification-driven
The session SHALL allow at most one capture, one vision decision, one input burst, and one post-action verification to be active for a session at any time.

#### Scenario: One cycle succeeds
- **WHEN** the target is valid, vision returns a confident allowed action, execution succeeds, and verification confirms the expected result
- **THEN** bounded history and counters update before the next fresh frame is requested

#### Scenario: Vision request is still pending
- **WHEN** a session awaits a visual decision or verification
- **THEN** it emits no speculative input and does not start another frame decision

### Requirement: Safety failures pause or stop without retry storms
The session SHALL apply configured consecutive limits for low confidence, invalid proposals, capture failure, vision failure, unchanged frames, and failed verification, and SHALL pause or fail when a limit is reached.

#### Scenario: Target becomes invalid
- **WHEN** the target closes, minimizes, changes identity, changes bounds, loses foreground after activation, becomes privilege-incompatible, or cannot be captured safely
- **THEN** the session pauses before input and identifies the bounded reason to the owner

#### Scenario: Consecutive failures reach the limit
- **WHEN** one configured failure counter reaches its server maximum
- **THEN** the loop stops requesting automatic actions and waits for an explicit owner decision or ends safely

### Requirement: Sessions enforce time, count, cadence, and cost limits
The manager SHALL enforce server-side maxima for lease duration, total actions, cycle count, per-burst duration, settle delay, frame dimensions, retained history, and vision retries.

#### Scenario: Session reaches a limit
- **WHEN** duration, action, cycle, or cost-related maximum is reached
- **THEN** no additional action executes and the session completes or pauses with a bounded limit reason

#### Scenario: Client requests a larger limit
- **WHEN** a frontend or model supplies a value above the server maximum
- **THEN** the request is rejected or clamped before authorization and the effective value is shown to the user

### Requirement: Control is chat-only and single-owner
Visual input schemas, leases, and sessions SHALL be unavailable to observer and background runtime modes and SHALL NOT be inherited by tasks, reconnects, or another connection.

#### Scenario: Background Agent searches for control tools
- **WHEN** a background registry is built or searched
- **THEN** no visual input or session-control schema is registered or discoverable

#### Scenario: Another chat connection attempts control
- **WHEN** a different owner tries to operate or resume the active session
- **THEN** the request is rejected and the current lease remains unchanged

### Requirement: Session activity is observable without exposing frames
The backend SHALL emit sanitized lifecycle, grounding, action, verification, limit, and error events with bounded metadata through the existing client connection.

#### Scenario: An action cycle runs
- **WHEN** the session observes, proposes, executes, and verifies an action
- **THEN** ordered events identify session, target label, stage, action metadata, confidence, timing, and outcome without raw image/base64 data or private reasoning

#### Scenario: No event subscriber exists
- **WHEN** the owner UI is temporarily unavailable or switching modes
- **THEN** the session remains bounded by backend policy and never treats missing presentation as authorization
