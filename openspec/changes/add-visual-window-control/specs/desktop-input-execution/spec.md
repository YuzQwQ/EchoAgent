## ADDED Requirements

### Requirement: Desktop input uses a canonical adapter contract
The system SHALL execute validated `move`, `click`, `scroll`, `key_press`, `key_hold`, and explicitly enabled `type_text` actions through a replaceable desktop-input adapter rather than exposing input-library methods to the model.

#### Scenario: Execute a supported action
- **WHEN** a validated allowed action reaches the adapter with a live cancellation token
- **THEN** the adapter executes only that canonical action and returns a structured result

#### Scenario: Input backend is unavailable
- **WHEN** the configured Windows input implementation cannot initialize or support the target
- **THEN** execution fails clearly without pretending the action occurred or silently selecting an unrestricted fallback

### Requirement: Every input burst is bounded before execution
The system SHALL validate action count, total duration, key-hold duration, click count, scroll distance, text length, keys, buttons, and coordinates against both server maxima and the current authorization.

#### Scenario: Burst is within all limits
- **WHEN** every action is canonical and within the lease or one-time confirmation scope
- **THEN** the complete frozen burst may proceed to final target validation

#### Scenario: One action exceeds a limit
- **WHEN** any action is unknown, malformed, unauthorized, or above a server or authorization limit
- **THEN** the entire burst is rejected before the first input event

### Requirement: Input is bound to a revalidated foreground window
The executor SHALL bind authorization to a concrete HWND, process id, title snapshot, and client bounds, SHALL automatically request activation of that exact target after approval when needed, and SHALL verify that it is the same visible, non-minimized, privilege-compatible foreground window immediately before every input burst.

#### Scenario: Authorized target remains valid
- **WHEN** handle, process, visibility, bounds, privilege, foreground ownership, and coordinate conversion still match the frozen target
- **THEN** normalized coordinates are converted against the current client rectangle and execution may continue without requiring a manual window switch

#### Scenario: Identity or activation changes
- **WHEN** activation fails or the handle, process, visibility, minimized state, privilege, foreground ownership, or coordinate transform no longer matches
- **THEN** no input is emitted and the caller receives a target-invalidated result

#### Scenario: Backend does not own foreground activation rights
- **WHEN** approval returns to a long-lived backend process while another application owns the foreground input queue
- **THEN** the executor temporarily attaches only to the current foreground and frozen target input threads, requests activation of the exact frozen HWND, detaches unconditionally, and emits no input unless foreground verification succeeds

### Requirement: Input execution is exclusive and cancellable
The system SHALL allow at most one input burst or control session to own the process-wide input lock and SHALL check cancellation between actions and during bounded holds.

#### Scenario: Another owner holds the input lock
- **WHEN** a second execution attempts to begin while the lock is held
- **THEN** the second execution is rejected or remains non-executing according to a bounded policy and never interleaves events

#### Scenario: Emergency stop occurs during a hold
- **WHEN** cancellation is signaled while a key or mouse button is held
- **THEN** the adapter stops subsequent actions and releases all tracked held inputs in unconditional cleanup

### Requirement: Dangerous desktop surfaces and shortcuts are denied
The input boundary SHALL deny secure desktop, UAC, unsupported elevated targets, lock-screen interaction, and configured system-level shortcuts regardless of model confidence or lease contents.

#### Scenario: Proposal includes a denied shortcut
- **WHEN** a burst requests a configured prohibited combination such as a lock, run, close, or secure-attention action
- **THEN** validation rejects the burst and records a bounded policy error

#### Scenario: Target requires unsupported privilege
- **WHEN** the target cannot be safely validated or controlled at the current integrity level
- **THEN** the adapter emits no input and reports an unsupported-target error

### Requirement: Execution results and Trace remain bounded
The adapter SHALL return action type, target identity reference, timing, cancellation, and success/error metadata without recording unrestricted typed text, raw screenshots, credentials, or model prompts.

#### Scenario: Text input is explicitly enabled
- **WHEN** an allowed text action executes
- **THEN** user confirmation may show a bounded safe preview while Trace stores only redacted length and action metadata

#### Scenario: Adapter raises an exception
- **WHEN** the native backend fails during execution
- **THEN** the result reports a sanitized error type and message after releasing any held input
