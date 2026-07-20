# One-Shot Task Runtime

## Purpose

Define the bounded, process-local runtime for authenticated one-shot background tasks, including isolated Agent context, explicit lifecycle transitions, cooperative cancellation, protected-tool confirmation, retention limits, and access-controlled task operations.

## Requirements

### Requirement: Users explicitly create bounded one-shot tasks
The system SHALL create background tasks only from an authenticated user command and SHALL validate configured limits for title, prompt, retained task count, and worker concurrency.

#### Scenario: Valid task is created
- **WHEN** an authorized user submits a non-empty prompt within configured limits
- **THEN** the system returns a unique task in `queued` or `running` state and schedules it at most once

#### Scenario: Model tries to create a task
- **WHEN** the main model selects from its canonical tool registry during phase 5A
- **THEN** no task-delegation tool is available and no background task is created implicitly

#### Scenario: Task input is invalid
- **WHEN** a prompt is empty or exceeds the configured limit
- **THEN** the request fails clearly without creating a task record

### Requirement: Task lifecycle transitions are explicit
Each task SHALL have one of `queued`, `running`, `waiting_confirmation`, `completed`, `failed`, or `cancelled`, and the manager SHALL reject operations that are invalid for the current state.

#### Scenario: Task completes
- **WHEN** the isolated Agent returns final natural-language content without another pending confirmation
- **THEN** the task transitions from running to completed with bounded result and completion timestamps

#### Scenario: Task execution fails
- **WHEN** Agent creation or execution raises an unhandled error
- **THEN** the task transitions to failed with a bounded readable error and no fabricated result

#### Scenario: Terminal task receives cancellation
- **WHEN** cancellation is requested for a completed, failed, or cancelled task
- **THEN** the manager returns the current terminal state without rerunning or rewriting the task

### Requirement: Task conversations are isolated from main chat
The system SHALL run every task with an independent in-memory conversation and task context budget, and SHALL NOT add task prompts, intermediate messages, raw tool results, or final results to the main Agent conversation or persistent history.

#### Scenario: Task runs while chat has history
- **WHEN** a task starts while the main Agent contains prior user and assistant messages
- **THEN** the task context excludes those session messages and the main history remains unchanged after completion

#### Scenario: Task process requests memory flush
- **WHEN** task-local Agent behavior invokes normal memory mutation or flush paths
- **THEN** data remains in the task-local in-memory manager and no conversation file is created or modified

### Requirement: Cancellation is cooperative and side-effect bounded
The system SHALL accept cancellation for queued, running, and waiting-confirmation tasks, mark the task cancelled once, discard later results, and remove task-owned pending confirmations.

#### Scenario: Queued task is cancelled
- **WHEN** the user cancels before a worker begins
- **THEN** the task never starts Agent execution and remains cancelled

#### Scenario: Running task is cancelled
- **WHEN** the user cancels during an in-flight LLM or read-only tool request
- **THEN** the task becomes cancelled immediately and any later worker output is discarded

#### Scenario: Waiting task is cancelled
- **WHEN** the user cancels a task waiting for tool confirmation
- **THEN** the pending confirmation is invalidated and the protected executor never runs

### Requirement: Runtime task data is bounded and non-persistent
The system SHALL keep phase-5A task records only for the current process, bound prompt/result/activity fields, and evict only terminal records when the retention limit is exceeded.

#### Scenario: Retention limit is reached
- **WHEN** another task is created after retained terminal records reach the configured maximum
- **THEN** the oldest terminal records are evicted without removing active tasks

#### Scenario: Process restarts
- **WHEN** the Echo backend restarts
- **THEN** prior phase-5A task records are absent and no task resumes automatically

### Requirement: Task control API is access controlled
The system SHALL expose read-authorized list/detail operations and admin-authorized create/cancel/confirmation operations using structured responses and errors.

#### Scenario: Authorized client polls tasks
- **WHEN** a client with read access requests the task list
- **THEN** the API returns bounded public snapshots ordered by most recent update

#### Scenario: Unauthorized client mutates a task
- **WHEN** a client without write authorization requests create, cancel, or confirmation
- **THEN** the API rejects the request and task state remains unchanged
