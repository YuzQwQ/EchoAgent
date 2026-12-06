## ADDED Requirements

### Requirement: Registration conflicts are explicit
Tool registration SHALL reject duplicate canonical names unless the caller explicitly requests replacement. Rejected registration SHALL preserve the prior instance, metadata and order. Replacement SHALL NOT transfer pending confirmation authority to a new instance.

#### Scenario: Two tools use one name
- **WHEN** a second tool registers without explicit replacement
- **THEN** registration fails before changing the registry

#### Scenario: A deliberate replacement occurs
- **WHEN** a valid replacement registers explicitly
- **THEN** its position stays stable and an approval frozen against the old instance cannot execute it

### Requirement: Tool parameter contracts are validated before exposure
BaseTool SHALL require an explicit schema. Registration SHALL validate canonical name agreement, object parameters, required properties and compatibility with the executor signature without executing the tool. The six legacy no-input tools SHALL expose empty object schemas and tolerate old ignored keyword arguments in their executors.

#### Scenario: A tool omits or misstates its schema
- **WHEN** its schema is absent, names another tool, requires an undeclared field or disagrees with its executor
- **THEN** registration fails and no invalid schema is exposed to a model
