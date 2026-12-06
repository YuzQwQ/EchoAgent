## ADDED Requirements

### Requirement: Task lifetime is visible to users
The task panel and user documentation SHALL state that task records and results exist only in the current backend process, disappear on backend restart, and do not resume automatically. This stage SHALL retain the process-local contract without persistence or migration.

#### Scenario: Backend restarts while tasks exist
- **WHEN** a new task manager is created after the old manager shuts down
- **THEN** it contains no previous task records and schedules no previous work

### Requirement: Cancellation checkpoints cover confirmation continuation
Task execution and confirmation continuation SHALL share a cancellation signal checked after blocking model calls and before protected dispatch or assistant history commits. Duplicate confirmation submissions SHALL NOT schedule multiple continuations. Cancellation SHALL discard later results without promising to interrupt already-running network or tool calls.

#### Scenario: Cancel races with confirmation continuation
- **WHEN** a continuation has started but is cancelled before the next tool dispatch
- **THEN** the tool does not execute and no late output changes the cancelled terminal state
