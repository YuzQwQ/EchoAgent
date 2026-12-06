## MODIFIED Requirements

### Requirement: Tool schemas remain behaviorally compatible
The system SHALL preserve canonical tool names, registration order, metadata and executor behavior. The six legacy no-input tools SHALL expose empty parameter objects instead of the unrelated action/content schema while accepting old ignored executor keywords. Parameterized schemas SHALL stay compatible. This remediation SHALL NOT introduce guessed aliases or rename existing canonical tools.

#### Scenario: Building schemas after metadata migration
- **WHEN** the Agent builds its model-visible tool array
- **THEN** names, order and parameterized contracts remain stable and no-input tools require no fabricated action

#### Scenario: An unregistered alternative spelling is requested
- **WHEN** a model uses a name absent from the canonical registry
- **THEN** the existing unknown-tool error remains authoritative
