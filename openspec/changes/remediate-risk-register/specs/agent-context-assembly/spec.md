## ADDED Requirements

### Requirement: Completed tool turns are removable as protocol groups
In trim mode the assembler SHALL remove earlier completed turns and earlier completed tool groups within the active turn, without splitting call/result pairs. It SHALL count serialized arguments and preserve system policies, the latest user input, the latest tool round and incomplete or ambiguous groups without mutating caller input. Protected overflow SHALL remain explicit. Compression notices SHALL warn against replaying omitted side effects.

#### Scenario: An earlier turn contains parallel tools
- **WHEN** an over-budget session includes an earlier completed turn with multiple tool calls and one result per call
- **THEN** that turn can be removed as a whole without orphan calls or results

#### Scenario: A tool is awaiting confirmation or a result
- **WHEN** a group contains an unmatched tool call or belongs to the latest tool round
- **THEN** its messages and arguments remain intact even if diagnostics report protected overflow

#### Scenario: One user request produces a long tool loop
- **WHEN** multiple completed tool groups for the current user request exceed the budget
- **THEN** older complete tool groups can be omitted while the current user input and latest tool group remain intact

### Requirement: Tool continuations recheck the context budget
Tool decisions and confirmation continuations SHALL recheck the budget before each model request without changing frozen confirmation arguments.

#### Scenario: A protected operation is approved
- **WHEN** confirmation resumes a tool continuation
- **THEN** frozen arguments execute at most once and the next model request receives freshly measured context

### Requirement: Recent observation context is bounded and chronological
When allowed, the Agent SHALL include at most three recent eligible L0 observations in chronological order within 1800 characters, with descriptions bounded to 400 characters. Observations SHALL NOT be authoritative current facts. Disabled injection SHALL emit no L0 content; historical recall SHALL honor cooldown and avoid duplicates. Aggregation SHALL retain three recent observations while moving older batches to L1.

#### Scenario: The observed scene changes
- **WHEN** several recent observations describe different scenes
- **THEN** the prompt labels their time and order, distinguishes the latest observation, and retains bounded prior context

#### Scenario: Observations are ignored or oversized
- **WHEN** a description is empty, ignored, or exceeds its per-item budget
- **THEN** empty and ignored observations are skipped and long descriptions are explicitly truncated
