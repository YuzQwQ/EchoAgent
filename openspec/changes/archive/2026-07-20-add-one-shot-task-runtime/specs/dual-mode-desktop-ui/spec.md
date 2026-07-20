## ADDED Requirements

### Requirement: Workbench provides a one-shot task view
Workbench SHALL provide a task view that creates explicit one-shot tasks, polls bounded runtime snapshots, displays lifecycle and activity, exposes readable terminal results, and offers only state-valid actions.

#### Scenario: User creates a task
- **WHEN** the user submits a valid task title and multiline prompt from the workbench task view
- **THEN** the task appears once with queued or running state and the task draft clears

#### Scenario: Task reaches a terminal state
- **WHEN** polling reports completed, failed, or cancelled
- **THEN** the task view displays the corresponding result or error without adding it to the chat conversation

#### Scenario: Task waits for confirmation
- **WHEN** polling reports `waiting_confirmation`
- **THEN** the task row displays bounded tool details and explicit allow-once and deny controls

#### Scenario: Task view is not mounted
- **WHEN** the user navigates to another workbench view or daily mode
- **THEN** task polling stops and the main Agent WebSocket remains unchanged

### Requirement: Task UI remains operational and bounded
The task view SHALL use the existing settings credentials, prevent duplicate submissions while a mutation is pending, bound rendered task/result content, and keep controls accessible at supported workbench sizes.

#### Scenario: Backend is unavailable
- **WHEN** a task request or poll fails
- **THEN** the view shows a readable error and retains user input that was not successfully submitted

#### Scenario: Cancellation is requested
- **WHEN** the user cancels a queued, running, or waiting task
- **THEN** the control is disabled during the request and the returned state replaces the local snapshot without creating a chat message
