## ADDED Requirements

### Requirement: Governed Skill candidates support typed visual metadata
The governed learning store SHALL support backward-compatible optional Skill subtype and validated metadata fields while preserving the behavior of existing Memory and general Skill candidates.

#### Scenario: Existing candidate file is loaded
- **WHEN** a schema-v1 candidate omits Skill subtype and metadata
- **THEN** it loads as an equivalent general candidate without data loss or activation changes

#### Scenario: Visual Skill candidate is reviewed
- **WHEN** an authorized administrator approves or rejects a pending visual Skill candidate
- **THEN** the existing review status, timestamp, note, authorization, conflict, and audit rules apply unchanged

#### Scenario: Visual metadata is returned through the API
- **WHEN** an authorized client lists learning candidates
- **THEN** general candidates remain compatible and visual candidates include only validated bounded subtype metadata

### Requirement: Visual evidence is not ordinary learned context
The governed learning store SHALL keep visual feedback records out of Memory context, general Skill search results, and Trace content.

#### Scenario: Chat context is assembled
- **WHEN** stored visual feedback exists
- **THEN** feedback labels, corrections, and cycle evidence are absent from ordinary chat context unless a dedicated visual Skill has been approved and selected for a matching grounding request
