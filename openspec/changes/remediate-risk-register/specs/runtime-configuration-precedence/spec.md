## ADDED Requirements

### Requirement: Startup defaults respect explicit process configuration
The backend SHALL read .env only from the project directory and SHALL preserve existing same-name process variables. For workspace selection it SHALL prefer ECHO_WORKSPACE_ROOT, then the persisted workspace_root, then ECHO_DEFAULT_WORKSPACE_ROOT, then the project default. Canonical model environment names SHALL retain precedence over legacy aliases.

#### Scenario: A launcher or deployment provides a value
- **WHEN** both a process variable and project .env define the same setting
- **THEN** the explicit process value survives startup regardless of cwd

### Requirement: Runtime setting lifetime is documented and verified
Authenticated model updates SHALL apply to the current backend process without writing model credentials to .env or server runtime JSON. Workspace selection SHALL retain its existing JSON persistence. Importing the config module and then saving through its default path SHALL work without relying on declaration ordering or rewriting unknown persisted fields.

#### Scenario: Backend restarts after a model-only update
- **WHEN** a fresh process starts without a client reapplying the update
- **THEN** startup configuration is read again rather than falsely advertised as server-persisted model settings
