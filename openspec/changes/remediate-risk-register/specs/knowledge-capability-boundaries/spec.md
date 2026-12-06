## ADDED Requirements

### Requirement: Optional knowledge is explicit
The Terraria adapter SHALL be documented as optional, requiring user-supplied corpus and embedding configuration. Startup SHALL only load a local index and SHALL NOT upload a corpus automatically. Empty or unavailable knowledge SHALL NOT disable chat. Paths SHALL resolve against the project root.

#### Scenario: No corpus is supplied
- **WHEN** the Agent starts without a local index or corpus
- **THEN** health reports knowledge unavailable and startup makes no embedding request

### Requirement: Explicit indexing is bounded and transactional
Explicit indexing SHALL split long sections, bound item count and characters per embedding request, and validate response ordering, count, dimensions and finite nonzero vectors. It SHALL publish a complete snapshot only after all batches and atomic disk replacement succeed. Failure SHALL retain the previous snapshot, expose a fixed diagnostic reason and permit retry.

#### Scenario: A later batch or index replacement fails
- **WHEN** explicit indexing fails after earlier batches succeeded
- **THEN** the old on-disk and in-memory index remain usable and a later explicit retry can succeed

### Requirement: Legacy memory placeholders preserve data without claiming capability
L3_knowledge and L4_profile SHALL remain storage compatibility fields, not active learning or retrieval capabilities. Loading and saving legacy histories SHALL preserve their values and unknown fields while normalizing missing supported layers. Knowledge references SHALL NOT automatically become profile or learned memory.

#### Scenario: Legacy history contains L3 and L4 records
- **WHEN** a supported legacy history is loaded and updated
- **THEN** prior records and unknown fields survive and no L3 or L4 runtime capability is advertised
