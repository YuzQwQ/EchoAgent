## Why

Echo can observe and describe a target window but cannot yet act on what she sees. A generic visually grounded input loop would let Echo interact with simple games and later desktop applications without game-specific state machines or private application APIs, while preserving explicit user control over a new high-risk capability.

## What Changes

- Add a generic visual window-control session that repeatedly captures one authorized window, requests a structured visual action, executes a bounded input burst, and verifies the resulting frame.
- Add structured visual grounding that returns scene summaries, normalized window-relative targets, bounded actions, expected changes, and confidence instead of free-form executable instructions.
- Add a replaceable Windows desktop-input adapter for mouse movement, clicking, scrolling, key presses, key holds, and Unicode text, with strict validation and a single global execution lock.
- Extend the existing one-time confirmation boundary with an explicit, revocable, short-lived control lease scoped to one window identity, an allowlist of actions and keys, duration, and operation limits.
- Add typed control-session events and a shared desktop control surface that remains visible across daily and workbench modes, including pause, resume, stop, current target, recent action, and emergency-stop state.
- Deliver the capability in three independently verifiable stages: single-step visual control, bounded continuous sessions, and user-experience/observability improvements.
- Keep game knowledge outside the runtime: no game-specific APIs, board parsers, gameplay state machines, or model-name aliases are introduced.
- Exclude secure desktop/UAC interaction, elevated-window bypass, unrestricted system shortcuts, hidden or minimized targets, online competitive/anti-cheat scenarios, and indefinite unattended control.

## Capabilities

### New Capabilities

- `visual-action-grounding`: Structured screenshot-to-action decisions with normalized coordinates, confidence, expected-change metadata, and invalid-output rejection.
- `desktop-input-execution`: Validated and cancellable Windows mouse/keyboard execution behind a replaceable adapter and global input lock.
- `visual-window-control-session`: Target-bound perception/action/verification sessions, bounded lifecycle, safety pauses, Trace events, and desktop controls.

### Modified Capabilities

- `agent-capability-policy`: Add a narrowly scoped control-lease policy decision while retaining one-time confirmation as the default for protected tools.
- `tool-execution-confirmation`: Define explicit creation, display, expiration, revocation, and non-reuse rules for control leases.
- `typed-frontend-runtime`: Add centralized typed parsing and state ownership for control-session protocol events.
- `dual-mode-desktop-ui`: Keep active control status and emergency stop available across daily and workbench modes without creating another Agent connection.

## Impact

- Backend: new visual grounding boundary, control-session manager, desktop input adapter, policy/confirmation extensions, sanitized Trace events, configuration limits, and tests using fake vision/input implementations.
- Frontend: typed control-session events/store, a workbench control panel, a minimal daily-mode active-control indicator, and always-available stop behavior.
- Windows integration: builds on the existing `pywin32` window identity and capture path; an MVP may use PyAutoGUI-compatible behavior internally, but the model-visible contract remains independent of any input library.
- Security: introduces deliberate mouse and keyboard effects, requiring exact target activation and foreground revalidation, action allowlists, bounded leases, emergency stop, and denial in observer/background runtime modes.
- Dependencies: may add a desktop-input package only after a phase-1 spike proves it is needed; direct Windows `SendInput` remains an implementation option for Unicode and game compatibility.
