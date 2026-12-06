# dual-mode-desktop-ui Specification

## Purpose
Define one shared desktop session across daily and workbench modes, including streaming, Electron window behavior, control review and task interaction.
## Requirements
### Requirement: Daily and workbench modes share one live session
Echo Desktop SHALL use one Renderer application, one AgentClient connection and one runtime message collection for daily and workbench modes. Switching modes MUST NOT reload the page, reconnect solely because of the mode change, or discard the current conversation.

#### Scenario: Switch to workbench during a session
- **WHEN** the user opens workbench after exchanging messages in daily mode
- **THEN** workbench displays the existing messages and continues through the same Agent connection

#### Scenario: Return to daily mode
- **WHEN** the user closes workbench
- **THEN** the daily view resumes without losing conversation or current connection state

### Requirement: Both composers use one send command
Daily quick input and the workbench composer SHALL invoke the same SessionStore send action and MUST apply the same validation, local user-message insertion, connection handling and error behavior.

#### Scenario: Send from daily input
- **WHEN** a connected user submits non-empty text from daily mode
- **THEN** the text is added once to the shared conversation and sent through AgentClient

#### Scenario: Send from workbench input
- **WHEN** a connected user submits the same kind of text from workbench
- **THEN** the system follows the same send behavior as daily mode

#### Scenario: Send while disconnected
- **WHEN** the user attempts to send while AgentClient is unavailable
- **THEN** the UI preserves the draft or reports the failure clearly and MUST NOT present the message as successfully delivered

### Requirement: Streaming replies remain coherent across views
Assistant chunks SHALL update one stable in-progress message and SHALL become a completed assistant message on `done`. A mode change during streaming MUST NOT duplicate, reset or split the reply.

#### Scenario: Mode changes during generation
- **WHEN** assistant chunks are arriving and the user switches between daily and workbench
- **THEN** both views render the same accumulated reply and subsequent chunks continue in that message

#### Scenario: Stream reports an error
- **WHEN** the stream fails before completion
- **THEN** the in-progress state ends and the user receives a visible, actionable error without fabricated completion

### Requirement: Workbench supports focused long-form interaction
Workbench SHALL show the complete runtime conversation, a multiline composer and clear generation/connection state. The composer MUST support Enter to send, Shift+Enter for a newline, pasted multiline text, growth from one through at most eight visible lines, and reset after a successful send.

#### Scenario: Write a multiline prompt
- **WHEN** the user inserts line breaks with Shift+Enter or pastes multiline content
- **THEN** the content remains intact and the composer grows until its maximum height before scrolling internally

#### Scenario: Submit a prompt
- **WHEN** the user presses Enter without Shift and the send succeeds
- **THEN** the prompt is sent once, the composer clears, and its height returns to minimum

### Requirement: Runtime activity is observable without overwhelming chat
Workbench SHALL provide a Trace view with level filtering, clear and copy operations, and an optional resizable detached window. Tool activity MAY appear as compact cards only when the structured event data proves the displayed tool name, state and result; raw JSON MUST remain collapsed or confined to a debug view by default.

#### Scenario: A tool succeeds
- **WHEN** a structured tool result event reports success
- **THEN** workbench may show a compact successful tool state with available key fields and Trace preserves the engineering event

#### Scenario: Trace is detached
- **WHEN** the user opens the detached Trace window
- **THEN** the embedded Trace view hides, the detached window receives the same in-memory events, and no second Agent connection is created

#### Scenario: Detached Trace closes
- **WHEN** the detached window closes
- **THEN** the embedded Trace view becomes available again with the same current TraceStore data

### Requirement: Shell mode changes preserve window behavior
Electron SHALL record the actual daily bounds before entering workbench, disable always-on-top in workbench, and restore the recorded bounds and daily always-on-top behavior when returning.

#### Scenario: Restore customized daily bounds
- **WHEN** the user enters workbench from a moved or resized daily window and later exits
- **THEN** the window returns to the prior position and size rather than retaining workbench bounds

#### Scenario: Repeated mode switching
- **WHEN** daily and workbench are toggled repeatedly
- **THEN** the window does not progressively grow, drift or permanently alter Live2D scale

### Requirement: Daily mode remains character-centered and efficient
Daily mode SHALL keep Live2D as the primary visual element and provide subtitle, quick input and high-frequency controls without presenting a miniature workbench. Low-frequency actions SHALL be grouped so they do not continuously crowd the stage.

#### Scenario: Daily mode is idle
- **WHEN** no panel or input is active
- **THEN** Echo remains visually dominant and controls do not obscure the character or subtitle region

#### Scenario: Open a low-frequency action
- **WHEN** the user opens settings, history or another secondary action
- **THEN** the action is available without permanently adding another prominent control to the stage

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
