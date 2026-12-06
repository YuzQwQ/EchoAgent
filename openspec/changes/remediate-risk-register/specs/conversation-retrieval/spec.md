## ADDED Requirements

### Requirement: Conversation recall defaults to local lexical retrieval
Conversation retrieval SHALL remain local lexical retrieval. Knowledge embedding configuration SHALL NOT authorize history uploads. An offline benchmark SHALL record lexical recall, semantic gaps, request cost and prerequisites for opt-in hybrid rollout. Provider failure or missing credentials SHALL NOT affect local search. Synthetic benchmarks SHALL NOT claim measured embedding quality or provider billing.

#### Scenario: Embedding service is unavailable
- **WHEN** a user explicitly searches conversation history with no usable embedding provider
- **THEN** bounded local lexical results remain available without a network request

### Requirement: Summary compaction commits a validated snapshot
Summary generation SHALL be serialized per Agent and SHALL leave active messages unchanged until a non-empty summary succeeds. The memory manager SHALL atomically validate and commit the old summary and selected prefix, bounded archive and new summary. A changed or cleared history MUST invalidate obsolete work.

#### Scenario: Summary provider fails
- **WHEN** generation fails or returns no summary
- **THEN** the original active messages and summary remain available without partial compaction

#### Scenario: Messages arrive during summary generation
- **WHEN** messages are appended while a selected prefix is being summarized
- **THEN** a successful commit preserves all appended messages and archives the selected prefix exactly once

#### Scenario: History is cleared during generation
- **WHEN** history is cleared or replaced before an old summary returns
- **THEN** the old result cannot resurrect the summary or overwrite current history
