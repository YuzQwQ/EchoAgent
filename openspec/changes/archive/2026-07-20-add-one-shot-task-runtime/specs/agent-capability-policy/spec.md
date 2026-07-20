## ADDED Requirements

### Requirement: Background Agents receive a mode-filtered registry
The system SHALL register and expose to a background Agent only canonical tools whose metadata explicitly includes `background`, while preserving the complete existing chat registry and schema order.

#### Scenario: Background registry is built
- **WHEN** an Agent is initialized in background mode
- **THEN** every registered tool declares `background` and chat-only tools are absent from both schemas and Tool Search results

#### Scenario: Chat registry is built
- **WHEN** the normal Agent is initialized in chat mode
- **THEN** its canonical tool names, schemas, order, and executor behavior remain unchanged

### Requirement: Phase-5A background capabilities are read-only
The phase-5A production background registry SHALL contain only explicitly selected read or external-read capabilities, with sensitive reads retaining confirmation intent.

#### Scenario: Background Agent searches knowledge
- **WHEN** it needs approved Vault, web, local text, time, or approved-learning information
- **THEN** it can discover and invoke the corresponding canonical read tool

#### Scenario: Background Agent attempts a write or control action
- **WHEN** it seeks file write, clipboard write, screenshot, observation, learning mutation, TTS, or system control capability
- **THEN** no such schema is registered or discoverable in the background registry

