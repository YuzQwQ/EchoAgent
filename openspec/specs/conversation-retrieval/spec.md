# Conversation Retrieval

## Purpose

Define bounded local archival and explicit read-only retrieval of prior messages from the configured Echo workspace session.

## Requirements

### Requirement: Summarized messages remain locally retrievable
The system SHALL preserve messages removed from active history for rolling summary in a bounded workspace-scoped archive.

#### Scenario: Oldest active turn is summarized
- **WHEN** rolling summary removes old messages from the active list
- **THEN** those messages are appended to the bounded archive before they leave active history

#### Scenario: Existing history lacks an archive
- **WHEN** a pre-phase-three conversation file is loaded
- **THEN** it is normalized with an empty archive without rewriting or losing existing messages

### Requirement: Conversation search is an explicit canonical tool
The system SHALL expose `search_conversation_history` as a read-only standard tool call over the current workspace session.

#### Scenario: Matching prior messages exist
- **WHEN** the model calls the tool with a valid query
- **THEN** it receives bounded ranked references, roles, and snippets from active, archived, or summary content

#### Scenario: No prior message matches
- **WHEN** no bounded history entry matches the query
- **THEN** the tool returns an empty result set and does not invent remembered content

### Requirement: Conversation retrieval is bounded and isolated
The system SHALL enforce query, result, snippet, and archive limits and SHALL NOT search another workspace or session.

#### Scenario: Result content is long
- **WHEN** a matching message exceeds the configured snippet limit
- **THEN** the returned snippet is truncated with an explicit indicator

#### Scenario: Workspace changes
- **WHEN** runtime resources refresh for a new workspace
- **THEN** subsequent searches use only the new workspace MemoryManager

### Requirement: Conversation retrieval Trace excludes content
The system SHALL emit retrieval diagnostics without complete queries, snippets, summaries, or message bodies.

#### Scenario: Search returns history matches
- **WHEN** conversation search completes
- **THEN** Trace contains result count, source references, roles, and scores only
