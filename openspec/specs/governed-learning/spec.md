# Governed Learning

## Purpose

Define the controlled path by which Echo may propose durable Memory or Skill learning, require explicit authorized review, and activate only approved bounded content without exposing sensitive data.

## Requirements

### Requirement: Candidate creation uses one canonical tool
The system SHALL expose `propose_learning_candidate` as the only model-callable entry for proposing governed Memory or Skill candidates.

#### Scenario: Standard proposal tool call
- **WHEN** the model returns a standard `propose_learning_candidate` tool call with valid kind, title, content, and reason
- **THEN** the system stores a pending candidate and returns its identifier without activating it

#### Scenario: No standard tool call
- **WHEN** the model returns ordinary text, DSML, an alias, or no tool call
- **THEN** the backend does not create a learning candidate

### Requirement: Pending candidates cannot affect behavior
The system SHALL exclude pending and rejected candidates from Memory and Skill context.

#### Scenario: Candidate awaits review
- **WHEN** a pending candidate exists and a new chat turn is assembled
- **THEN** its title, content, and reason are absent from model context

#### Scenario: Candidate is rejected
- **WHEN** a candidate has been rejected
- **THEN** it remains auditable in storage but is never injected into model context

### Requirement: Candidate storage is bounded and safe
The system SHALL validate candidate fields, reject obvious sensitive values, enforce configured limits, prevent active duplicates, and persist updates atomically under the current workspace.

#### Scenario: Sensitive content is proposed
- **WHEN** candidate text contains an API key, authorization secret, private key, or obvious credential assignment
- **THEN** creation fails with `sensitive_content` and no candidate is written

#### Scenario: Duplicate active candidate is proposed
- **WHEN** an identical pending or approved kind/title/content already exists
- **THEN** the system returns the existing candidate identifier without creating a duplicate

#### Scenario: Workspace changes
- **WHEN** the configured Echo workspace changes and runtime resources refresh
- **THEN** subsequent candidate reads and writes use only the new workspace learning store

### Requirement: Reviews are explicit and authorized
The system SHALL allow candidate listing with read access and SHALL require admin/write access for approve or reject decisions.

#### Scenario: Candidate is approved
- **WHEN** an authorized administrator approves a pending candidate
- **THEN** its status becomes approved with review timestamp and optional bounded note

#### Scenario: Candidate is rejected
- **WHEN** an authorized administrator rejects a pending candidate
- **THEN** its status becomes rejected and it cannot become active without a future explicit revision flow

#### Scenario: Conflicting review is requested
- **WHEN** a reviewer attempts to approve a rejected candidate or reject an approved candidate
- **THEN** the system returns a conflict error and preserves the original decision

### Requirement: Approved learning enters typed context sources
The system SHALL inject approved Memory as bounded memory context and SHALL make approved Skill available through explicit bounded `search_approved_learning` retrieval instead of eager context injection when Skill search mode is enabled.

#### Scenario: Approved memory is assembled
- **WHEN** an approved Memory candidate exists
- **THEN** a bounded user-approved memory message is supplied to ContextAssembler on the next turn

#### Scenario: Approved skill is available on demand
- **WHEN** an approved Skill candidate exists and Skill search mode is enabled
- **THEN** it is absent from ordinary context and can be returned only by an explicit standard `search_approved_learning` call

#### Scenario: Pending or rejected learning is searched
- **WHEN** a learning search is performed
- **THEN** pending and rejected candidates are excluded from all results

#### Scenario: Eager rollback mode is selected
- **WHEN** `ECHO_APPROVED_SKILL_MODE` is `eager`
- **THEN** approved Skill uses the previous bounded context injection behavior without changing stored candidates

### Requirement: Approved learning retrieval is bounded and sanitized
The system SHALL bound approved-learning queries, results, and snippets and SHALL keep candidate content out of Trace.

#### Scenario: Approved learning matches a query
- **WHEN** the model explicitly searches approved learning with a valid kind and query
- **THEN** results contain bounded approved candidate identifiers, kinds, titles, and content snippets

#### Scenario: Learning retrieval is traced
- **WHEN** approved-learning search completes
- **THEN** Trace contains result count, identifiers, kinds, and scores but excludes titles, content, reasons, and query text

### Requirement: Learning events are observable and sanitized
The system SHALL produce structured events for candidate creation, review, and approved-context activation without including complete candidate content or credentials.

#### Scenario: Candidate is created through the tool loop
- **WHEN** a proposal tool call succeeds
- **THEN** Trace includes candidate id, kind, status, and duplicate state but excludes title, content, reason, and tool arguments

#### Scenario: Approved context is loaded
- **WHEN** approved learning is included in a chat context
- **THEN** Trace reports only Memory/Skill counts, identifiers, and bounded size metadata

### Requirement: Governed learning can be disabled safely
The system SHALL support disabling governed learning without deleting persisted candidates or changing existing conversation history.

#### Scenario: Feature is disabled
- **WHEN** `ECHO_GOVERNED_LEARNING_ENABLED` is false at startup
- **THEN** the proposal tool is not registered and approved learning is not injected, while the candidate file remains unchanged
