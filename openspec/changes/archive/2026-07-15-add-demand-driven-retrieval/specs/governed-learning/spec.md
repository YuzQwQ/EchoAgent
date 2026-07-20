## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Approved learning retrieval is bounded and sanitized
The system SHALL bound approved-learning queries, results, and snippets and SHALL keep candidate content out of Trace.

#### Scenario: Approved learning matches a query
- **WHEN** the model explicitly searches approved learning with a valid kind and query
- **THEN** results contain bounded approved candidate identifiers, kinds, titles, and content snippets

#### Scenario: Learning retrieval is traced
- **WHEN** approved-learning search completes
- **THEN** Trace contains result count, identifiers, kinds, and scores but excludes titles, content, reasons, and query text
