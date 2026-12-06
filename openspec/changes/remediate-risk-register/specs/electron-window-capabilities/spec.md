## ADDED Requirements

### Requirement: Windows expose only their required bridge capabilities
Main, trace and motion windows SHALL use distinct sandboxed preloads. Trace SHALL only receive trace snapshots and request clear/readiness; motion SHALL only receive motion definitions and select an allowed motion. Auxiliary windows SHALL have no capture, workspace, shell, focus-handoff or application-close capability and media requests SHALL be denied.

#### Scenario: Auxiliary content attempts main-window operations
- **WHEN** a trace or motion window requests a privileged main IPC directly
- **THEN** sender validation rejects it without any side effect even if it knows the channel name

### Requirement: Privileged IPC validates the complete sender identity
Every privileged handler SHALL verify the expected live webContents, its main frame and exact trusted page path. Development pages SHALL match the configured loopback origin and role-specific page. New windows and untrusted navigation SHALL be denied.

#### Scenario: Frame or page identity differs
- **WHEN** an unknown window, subframe, navigated document or destroyed sender emits a privileged message
- **THEN** no privileged operation or cross-window forward occurs

### Requirement: Cross-window payloads are validated and bounded
Trace forwarding SHALL accept only bounded JSON snapshots with at most 1000 valid trace events, permitted levels, bounded structure and at most 1 MiB. The main process SHALL redact credential-like fields and free text before forwarding. Mode and motion operations SHALL validate their own bounded inputs.

#### Scenario: Malformed or excessive trace is sent
- **WHEN** trace has wrong event structure, cyclic/deep content, invalid levels or exceeds count or byte limits
- **THEN** the main process drops it and the last valid detached view remains usable

#### Scenario: Valid sanitized trace is sent
- **WHEN** the main renderer sends a bounded snapshot
- **THEN** the detached view displays and copies safe text and its clear request reaches only the main store
