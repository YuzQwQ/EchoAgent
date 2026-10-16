## ADDED Requirements

### Requirement: Visual Skill candidates have a typed review presentation
The workbench learning review SHALL distinguish visual Skills from general Skills and show their bounded target scope, task cues, rules, evidence references, version lineage, and review status without exposing raw JSON or screenshots.

#### Scenario: Pending visual Skill is displayed
- **WHEN** the API returns a pending `skill_type=visual` candidate
- **THEN** the reviewer can inspect its scope, rules, evidence count, reason, and lineage before using the existing approve or reject controls

#### Scenario: General candidate is displayed
- **WHEN** a Memory or general Skill has no visual metadata
- **THEN** it keeps the existing presentation and review behavior

### Requirement: Control-cycle feedback uses an explicit selection
The workbench SHALL let the user select a retained visual-control cycle and submit bounded feedback fields without inferring a correction from log text.

#### Scenario: User labels a retained cycle
- **WHEN** the user opens feedback for a visible retained cycle, selects a verdict, and provides a bounded label and correction
- **THEN** the frontend submits the exact session id, cycle, and fields through the canonical feedback path and shows the backend result

#### Scenario: Cycle is no longer available
- **WHEN** the selected cycle has expired, been pruned, or belongs to a disconnected owner
- **THEN** the UI preserves no false success state and displays the typed backend error
