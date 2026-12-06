## Purpose

Provide a stable local source launcher for Echo development and everyday use, with observable service lifecycle and debugging tools so editing application code does not require rebuilding a distribution executable.

## ADDED Requirements

### Requirement: Double-click bootstrap reports bounded window readiness
The double-click entry SHALL report startup progress and wait at most 30 seconds for renderer initialization after spawning the control process. Only after the trusted renderer has rendered its initial state SHALL the window show and focus and the bootstrap console exit successfully, leaving the control process independent. Failure SHALL remain visible and clean up only the newly spawned unready process tree. Foreground CLI use SHALL remain supported.

#### Scenario: Control renderer is ready
- **WHEN** the trusted renderer completes its initial state render
- **THEN** the control window shows and focuses, the double-click console exits and the control window continues independently

#### Scenario: Process exits early or never initializes
- **WHEN** the spawned process exits before readiness, reports initialization failure or times out
- **THEN** the entry reports failure, retains a readable console error and cleans up its unready child without affecting an existing launcher

#### Scenario: An existing launcher is reused
- **WHEN** the control process cannot acquire the single instance lock
- **THEN** it reports reuse, requests focus for the existing window and lets the new bootstrap exit successfully

### Requirement: Stable source entry and selectable modes
The launcher SHALL provide a double-click Windows entry and selectable development and local modes without requiring distribution packaging. It MUST resolve the project directory independently of the caller's working directory.

#### Scenario: Launch from a shortcut
- **WHEN** the entry is opened outside the project directory
- **THEN** the control window locates the same project and offers both modes

### Requirement: Development changes have a short feedback loop
Development mode SHALL enable frontend hot updates and backend source reload, retain the desktop preload bridge, and provide desktop restart for main-process changes and backend restart for environment changes.

#### Scenario: Edit application sources
- **WHEN** a developer changes Vue or Python source in development mode
- **THEN** the relevant frontend update or backend reload occurs without creating a packaged executable

#### Scenario: Restart after an environment edit
- **WHEN** the user edits the project environment file and restarts the owned backend
- **THEN** the new backend reads the updated environment file

### Requirement: Local mode uses built frontend files
Local mode SHALL build and type-check the renderer, run the backend without source reload, and open the desktop using local built files.

#### Scenario: Renderer build fails
- **WHEN** local mode encounters a type or build error
- **THEN** the error is visible and the desktop is not reported as ready

### Requirement: Ordered and cancellable process lifecycle
The launcher SHALL wait for backend and development frontend readiness before opening the desktop. It MUST prevent duplicate starts, support stop during startup, expose failed exits, and terminate owned process trees on stop or control-window close.

#### Scenario: Stop while starting
- **WHEN** the user stops while a service is starting or the renderer is building
- **THEN** pending startup is cancelled and no later desktop or service is spawned for that request

#### Scenario: Close the launcher
- **WHEN** the control window closes during an active session
- **THEN** all owned service descendants are stopped before exit

### Requirement: Existing processes retain ownership
The launcher MUST NOT terminate arbitrary processes by port. An existing compatible healthy backend SHALL be shown as external, while an unrelated occupied backend or frontend port SHALL produce an actionable conflict. External backends MUST remain running on stop and MUST NOT be restarted by the launcher.

#### Scenario: Reuse an external backend
- **WHEN** a compatible Echo backend is already healthy on the configured port
- **THEN** it is marked external and survives launcher stop

### Requirement: Bounded and redacted diagnostics
The launcher SHALL expose separate service status and log views, bound stored and rendered logs, and redact configured credentials and credential-like output before displaying or persisting it. The environment file MUST NOT be copied into launcher settings.

#### Scenario: A process prints credentials
- **WHEN** a child writes configured secrets or credential fields to stdout or stderr
- **THEN** the control view and log file contain redacted values

### Requirement: Explicit maintenance and debugging actions
The launcher SHALL offer environment checks, explicit dependency synchronization, desktop developer tools, API documentation, and environment-file access. Dependency synchronization MUST run only while services are stopped and MUST preserve lockfile-controlled frontend versions.

#### Scenario: Inspect an unavailable dependency
- **WHEN** environment checks detect a missing runtime or dependency
- **THEN** the launcher shows a readable error without silently installing packages

#### Scenario: Open developer tools
- **WHEN** the user requests developer tools for a running owned desktop
- **THEN** its renderer developer tools open without restarting the backend
