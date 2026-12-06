## ADDED Requirements

### Requirement: Confirmation resume revalidates current authority
The runtime SHALL reevaluate current policy and runtime mode before consuming an approved operation, bind approval to the frozen tool and metadata, and only waive an explicit confirmation requirement. Approval SHALL remain single use and owner bound.

#### Scenario: Policy changes while awaiting approval
- **WHEN** the current mode, policy denial, tool instance or metadata invalidates the pending operation
- **THEN** approval does not execute it and the runtime records a structured rejection

### Requirement: Input and file effects are explicitly bounded
Single step control SHALL require explicit action scope and required key/button scopes before capture. Local text writes SHALL declare confirmation intent and reject escaping or special paths and excessive UTF-8 content before filesystem effects.

#### Scenario: Missing or excessive scope
- **WHEN** action scope is missing, a link escapes the workspace, or content exceeds write limits
- **THEN** no capture, input or file creation occurs

### Requirement: Session cleanup precedes replacement
Lease and pending storage SHALL be bounded. Every session exit SHALL revoke its lease and release held input before replacement. Event delivery failures SHALL be observable and cancel further input.

#### Scenario: Old session is terminal but still cleaning up
- **WHEN** a new session is requested while the previous worker is still alive
- **THEN** the new session cannot dispatch input or share the old cleanup lifecycle

### Requirement: Native input uses one physical coordinate domain
Windows capture, geometry and input SHALL use a restoring thread DPI context and frozen physical client geometry. Native input SHALL use SendInput, revalidate foreground and geometry per action, report partial insertion, and attempt all held releases after failure or cancellation.

#### Scenario: Target moves or native insertion fails
- **WHEN** geometry changes before dispatch or SendInput inserts fewer events than requested
- **THEN** further actions stop, held inputs are released where possible and the result identifies the failure

#### Scenario: Coordinate evidence is reported
- **WHEN** the DPI and multiple monitor matrix is verified
- **THEN** simulated cases and actual hardware cases are reported separately, with unavailable hardware marked untested
