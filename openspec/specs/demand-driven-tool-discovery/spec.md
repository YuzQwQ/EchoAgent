# Demand-Driven Tool Discovery

## Purpose

Define explicit, bounded discovery of canonical Echo tools so model-visible schemas can grow on demand without backend intent guessing or hidden execution.

## Requirements

### Requirement: Tool discovery uses one canonical entry
The system SHALL expose `search_tools` as the canonical model-callable entry for discovering tool schemas in discovery mode.

#### Scenario: Model searches for a capability
- **WHEN** the model returns a valid standard `search_tools` tool call
- **THEN** the system returns bounded registered catalog matches without executing any matched tool

#### Scenario: No standard search call
- **WHEN** the model emits ordinary text, DSML, an alias, or no tool call
- **THEN** the backend does not search the catalog or expose additional schemas

### Requirement: Discovered schemas expand later rounds only
The system SHALL expose only exact registered schemas returned by discovery in subsequent rounds of the same tool loop.

#### Scenario: Search returns matching tools
- **WHEN** `search_tools` returns one or more registered canonical names
- **THEN** those schemas are added to the next model tool request while `search_tools` remains available

#### Scenario: Hidden tool name is requested
- **WHEN** the model requests a registered tool that has not been exposed in the current discovery loop
- **THEN** the system returns `tool_not_discovered` and does not execute it

### Requirement: Catalog ranking is deterministic and bounded
The system SHALL rank catalog matches using canonical metadata and enforce configured query, result, and field limits.

#### Scenario: Exact canonical name is searched
- **WHEN** a query contains an exact canonical tool name
- **THEN** that tool ranks ahead of partial description-only matches

#### Scenario: No catalog entry matches
- **WHEN** no registered tool matches the normalized query terms
- **THEN** the tool returns an empty result set without fabricating a capability

### Requirement: Full-catalog rollback remains available
The system SHALL support a configured full-catalog mode that exposes all registered schemas with existing execution behavior.

#### Scenario: Discovery is disabled
- **WHEN** `ECHO_TOOL_DISCOVERY_MODE` is `full`
- **THEN** every registered canonical schema is supplied as before and no discovery gate blocks execution

### Requirement: Discovery Trace is sanitized
The system SHALL emit discovery diagnostics without including complete user input, search arguments, tool descriptions, or executor payloads.

#### Scenario: Schemas are expanded
- **WHEN** a discovery result expands the current schema set
- **THEN** Trace reports mode, round, result count, and canonical names only
