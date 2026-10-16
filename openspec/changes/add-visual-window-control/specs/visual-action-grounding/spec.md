## ADDED Requirements

### Requirement: Vision returns a structured bounded action proposal
The system SHALL request visual control decisions through a validated schema containing a bounded scene summary, zero or one bounded action burst, an expected visible change, confidence, and an optional pause reason.

#### Scenario: Vision proposes a valid action
- **WHEN** the current authorized-window frame and objective support a confident allowed action
- **THEN** the grounding boundary returns the canonical action type, validated parameters, expected change, confidence, and bounded summary without executable prose

#### Scenario: Vision decides not to act
- **WHEN** the frame is ambiguous, unsafe, unchanged, or insufficient to choose an allowed action
- **THEN** the grounding boundary returns no action and a bounded reason that causes the caller to pause or request help

### Requirement: Visual targets use target-window-relative coordinates
Pointer targets SHALL use normalized client-area coordinates in the inclusive range `[0, 1]` and SHALL be converted to screen coordinates only after the authorized target has been revalidated.

#### Scenario: Model identifies a clickable target
- **WHEN** the model selects a point inside the captured client frame
- **THEN** it returns normalized coordinates that remain tied to that frame and target identity

#### Scenario: Coordinates are outside the frame
- **WHEN** a proposal contains non-finite or out-of-range coordinates
- **THEN** validation rejects the proposal and no input action is produced

### Requirement: Action proposals are restricted to the supplied grammar
The grounding boundary SHALL accept only canonical actions, keys, buttons, counts, distances, and durations included in the current request allowlist and server-side limits.

#### Scenario: Model requests an unknown or disallowed action
- **WHEN** vision returns an alias, arbitrary code, an unknown action, a disallowed key, or an over-limit duration
- **THEN** the result is rejected without alias mapping, argument repair, or executor invocation

#### Scenario: Model wraps an action in prose
- **WHEN** the response lacks a valid structured action object even if prose appears to describe an input
- **THEN** the system treats the response as invalid and does not infer an action from the prose

### Requirement: Grounding context is bounded and excludes raw reasoning
The system SHALL provide only the current frame, objective, allowlist, bounded recent action/outcome summaries, and previous expected change needed for the next decision, and SHALL NOT expose or persist raw model chain-of-thought.

#### Scenario: Session has a long action history
- **WHEN** recent history exceeds the configured grounding limit
- **THEN** only the bounded newest summaries and aggregate counters are sent to vision

#### Scenario: Activity is shown to the user
- **WHEN** a visual decision is emitted to Trace or the control UI
- **THEN** it includes bounded scene/action/confidence metadata rather than raw prompts, image data, or private reasoning

### Requirement: Post-action verification distinguishes change from success
The system SHALL evaluate the post-action frame against the expected visible change and SHALL NOT treat pixel difference alone as semantic success.

#### Scenario: Frame changes as expected
- **WHEN** the post-action observation matches the proposal's expected change with sufficient confidence
- **THEN** verification records success and the session may continue within its limits

#### Scenario: Pixels change but the objective does not progress
- **WHEN** frame-change metadata reports activity but visual verification rejects the expected outcome
- **THEN** the system records a failed verification and applies the configured retry or pause limit

#### Scenario: Input dispatch produces no measurable frame effect
- **WHEN** native input dispatch returns without error but the post-action frame remains below the configured deterministic change floor
- **THEN** the system records `effect_not_observed`, does not accept a positive vision verdict, and does not claim the action affected the application

#### Scenario: Target activation changes window rendering
- **WHEN** bringing the frozen target to foreground changes focus styling before input
- **THEN** verification uses a fresh post-activation pre-input baseline and does not attribute the focus-only change to the action
