# Workbench Learning Review

## Purpose

Define the workbench experience for browsing and explicitly reviewing governed learning candidates while preserving backend authorization and Agent session boundaries.

## Requirements

### Requirement: Workbench exposes a learning review view
The workbench SHALL provide a dedicated navigation view for governed learning candidates without creating another Agent session or WebSocket.

#### Scenario: User opens learning review
- **WHEN** the user selects the learning review navigation item
- **THEN** the current workspace candidates are loaded through the existing backend connection settings

### Requirement: Candidate information is readable
The review view SHALL show candidate kind, title, reason, content, status, creation time, and review metadata without displaying raw JSON.

#### Scenario: Pending candidate is displayed
- **WHEN** a pending candidate is returned by the API
- **THEN** its review information and approve/reject controls are visible in a bounded, scrollable layout

#### Scenario: No candidates match the filter
- **WHEN** the selected status contains no candidates
- **THEN** the view displays a quiet empty state and does not fabricate entries

### Requirement: Review actions reflect backend truth
The workbench SHALL update candidate state only after a successful authorized review response.

#### Scenario: Approval succeeds
- **WHEN** the user approves a pending candidate and the backend confirms the review
- **THEN** the displayed candidate moves to approved state and a sanitized review event enters TraceStore

#### Scenario: Review fails
- **WHEN** authorization, validation, or network failure prevents review
- **THEN** the candidate remains pending in the UI and a readable error is displayed

### Requirement: Review controls are status-aware
The workbench SHALL expose approve and reject controls only for pending candidates and SHALL support filtering by pending, approved, rejected, or all.

#### Scenario: Approved candidate is viewed
- **WHEN** an approved candidate is displayed
- **THEN** no approve or reject action is offered for that candidate
