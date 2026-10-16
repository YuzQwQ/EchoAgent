## ADDED Requirements

### Requirement: Visual feedback is explicit and cycle-bound
The system SHALL record visual feedback only from a canonical standard tool call that identifies an owner-scoped retained visual-control session and cycle.

#### Scenario: User correction is recorded
- **WHEN** the model calls `record_visual_feedback` with a valid owned session, retained cycle, bounded verdict, label, and correction
- **THEN** the system stores an immutable sanitized feedback record referencing that cycle without activating behavioral guidance

#### Scenario: Feedback is ambiguous or foreign
- **WHEN** a feedback call omits the session or cycle, references an unavailable cycle, or targets another connection owner's session
- **THEN** the system returns a typed error and stores no feedback

#### Scenario: Ordinary prose mentions a visual correction
- **WHEN** the user or model emits correction prose without a standard `record_visual_feedback` tool call
- **THEN** the backend does not infer, parse, or persist visual feedback

### Requirement: Visual Skill drafts are structured and governed
The system SHALL create text-only visual Skill drafts as pending governed candidates with validated literal target scope, task cues, rules, evidence references, and optional version lineage.

#### Scenario: Draft references valid evidence
- **WHEN** `propose_visual_skill_candidate` references valid stored feedback and supplies bounded typed metadata
- **THEN** one pending `skill_type=visual` candidate is stored and remains inactive until authorized approval

#### Scenario: Draft contains invalid evidence or scope
- **WHEN** a draft references missing evidence, mixes incompatible target scopes, uses regex or executable content, or exceeds configured bounds
- **THEN** creation fails without writing or activating a candidate

#### Scenario: Candidate is pending or rejected
- **WHEN** a visual Skill has not been approved or has been rejected
- **THEN** it is excluded from all visual grounding requests

### Requirement: Relevant approved Skills are retrieved within strict bounds
The system SHALL select only approved visual Skills whose literal target scope and task cues match the requested visual-control session, subject to configured count and character budgets.

#### Scenario: Relevant approved Skill exists
- **WHEN** a new visual-control session is prepared for a matching target and objective
- **THEN** the system freezes a bounded set of approved visual Skill identifiers and guidance for that session

#### Scenario: Skill is unrelated or malformed
- **WHEN** an approved candidate has a nonmatching target, no task relevance, unsupported metadata, or exceeds the remaining context budget
- **THEN** it is not supplied to visual grounding

#### Scenario: Approval changes during a running session
- **WHEN** candidate review state changes after a session's Skill selection was frozen
- **THEN** the running session keeps its frozen selection and the next session performs a fresh retrieval

### Requirement: Learned guidance remains advisory and permission-neutral
The system SHALL present approved visual Skills to grounding as bounded advisory recognition guidance and SHALL NOT allow them to modify authorization or execution controls.

#### Scenario: Skill suggests an action outside the Lease
- **WHEN** learned guidance implies a key, button, action, coordinate, duration, or target outside the active Lease and action grammar
- **THEN** existing validation and policy reject the action exactly as if no Skill were present

#### Scenario: Current frame conflicts with a Skill
- **WHEN** current visual evidence does not support a confident safe action despite an approved Skill
- **THEN** grounding returns no action and a pause reason instead of treating the Skill as proof

### Requirement: Recent control history carries actionable bounded context
The system SHALL retain normalized action summaries, expected changes, verification outcomes, and error types for recent cycles and SHALL include only a bounded newest subset in subsequent grounding requests.

#### Scenario: A location was successfully acted on
- **WHEN** a prior cycle successfully verifies a pointer action
- **THEN** the next grounding request identifies the normalized action and successful result so an unnecessary repeat can be avoided

#### Scenario: Session history exceeds its limit
- **WHEN** recorded cycles exceed configured history or grounding context limits
- **THEN** the oldest summaries are omitted without retaining frames or raw reasoning

### Requirement: Visual learning is independently disableable and sanitized
The system SHALL gate visual feedback tools, retrieval, and grounding injection behind an independent configuration flag and SHALL emit only sanitized learning metadata.

#### Scenario: Visual learning is disabled
- **WHEN** `ECHO_VISUAL_SKILL_LEARNING_ENABLED` is false
- **THEN** visual feedback and draft tools are unavailable, no learned guidance enters grounding, stored records remain unchanged, and ordinary visual control continues

#### Scenario: Visual learning activity is traced
- **WHEN** feedback is recorded, a draft is proposed, or approved guidance is selected
- **THEN** events include bounded identifiers, counts, status, and verdict but exclude screenshots, correction text, rules, full objectives, credentials, and private reasoning
