## Context

Echo currently has canonical tools for visible-window enumeration, window screenshots, and free-form vision analysis. Protected tools use exact one-time confirmation, background Agents are intentionally read-only, the main Agent tool loop is synchronous and bounded, and the Vue/Electron frontend centralizes WebSocket events in one typed AgentClient.

Visual desktop control introduces a different execution shape. Gameplay needs repeated perception and input over several seconds or minutes, while per-action confirmation makes continuous interaction unusable. At the same time, a permanent or window-agnostic input grant would be unsafe. The design therefore separates generic control-session lifecycle from game state: the runtime knows only the authorized window, objective, recent observations/actions, lease limits, and verification outcome. The vision model interprets game-specific meaning on each frame.

The first target is simple, slow, windowed games. Cloud vision latency, coordinate uncertainty, Windows focus behavior, and game input compatibility are expected constraints.

## Goals / Non-Goals

**Goals:**

- Let Echo choose and execute bounded mouse/keyboard actions from a target-window screenshot without game-specific APIs or parsers.
- Keep every coordinate relative to a revalidated window identity and every continuous run inside an explicit short-lived user grant.
- Provide a closed perception/action/verification loop that pauses safely when confidence, target identity, focus, or observed progress is insufficient.
- Keep control observable and immediately stoppable from both daily and workbench modes.
- Make vision, capture, input, timing, and storage boundaries replaceable and independently testable.
- Deliver three stages with independent acceptance gates and rollback switches.

**Non-Goals:**

- High-speed platformers, shooters, rhythm games, competitive online play, anti-cheat bypass, or deterministic real-time control.
- Game-specific state machines, memory inspection, process injection, accessibility-tree automation, private game APIs, or OCR/board parsers written for one title.
- Secure desktop, UAC, lock screen, elevated-window bypass, hidden/minimized-window input, or unrestricted system shortcuts.
- Indefinite unattended operation, background-task inheritance, observer-mode autonomous control, or automatic lease renewal.
- Exposing raw model reasoning, arbitrary generated code, shell commands, or an unrestricted PyAutoGUI API.

## Decisions

### 1. Use a generic session manager outside the normal Agent tool loop

`VisualWindowControlManager` owns bounded sessions and runs at most one active input session. The chat Agent may request a single step, request a lease-backed session, query status, pause, resume, or stop, but it does not keep a long tool loop open for every frame.

The manager maintains only generic lifecycle data: session id, owner, target identity, objective, allowed actions/keys, limits, lease, recent bounded history, last frame metadata, and last verified result. Game meaning remains inside per-frame vision output.

Alternatives considered:

- Repeated canonical tool calls from the main Agent were rejected because the existing five-round loop is too short, chat becomes blocked, and confirmation continuity becomes awkward.
- A game-specific controller was rejected because it would duplicate state logic and prevent reuse for normal desktop applications.
- Reusing one-shot background tasks was rejected because background registries are intentionally read-only and control must remain foreground-owned and immediately visible.

### 2. Deliver single-step control before continuous control

Phase 1 performs exactly one cycle: capture, structured vision proposal, existing one-time confirmation, one bounded action burst, settle, recapture, and verification. No reusable lease exists in this phase.

The phase-1 model-visible path uses two canonical operations: `propose_window_action` captures and grounds one frozen proposal, while `execute_window_action` accepts only the resulting opaque proposal id. The execution policy resolves that id to the frozen target/action preview before requesting one-time confirmation. This ensures the user approves the actual proposed input rather than a vague objective, and the proposal cannot be edited through execution arguments.

Phase 2 adds the control manager, short-lived lease, repeated loop, global stop, pause/resume, and bounded history only after phase-1 coordinate and input evidence passes.

Phase 3 adds the workbench panel, daily-mode status/stop surface, richer sanitized activity, and interaction polish without changing the action grammar.

This sequencing prevents an unreliable single action from being multiplied into an unsafe autonomous loop.

### 3. Bind control to a concrete Windows target identity

Window selection may begin from a title query, but authorization freezes a target identity containing at least HWND, process id, exact title snapshot, and current bounds. Proposal capture verifies that the handle still exists, remains visible and non-minimized, and belongs to the same process; it may capture the explicitly requested visible window while Echo is foreground. Before every input burst, the runtime revalidates that exact identity and bounds, activates that exact HWND when needed, and confirms it became foreground.

Coordinates are normalized to the target client area in `[0, 1]` and converted only after foreground revalidation. A changed handle, process, client rectangle, visibility/minimized state, privilege level, failed activation, or unsupported DPI conversion pauses before input. Merely finding another window with a similar title never transfers authorization.

Because approving in Echo activates Echo's own window, the Electron shell first performs a bounded visual-execution focus handoff for approved visual actions: it temporarily removes always-on-top state, hides Echo, and only then sends the approval to the backend. Hiding Echo relinquishes its foreground ownership but does not assume Windows will restore the intended target. The backend temporarily attaches its input thread to the current foreground and exact frozen-target threads, requests activation of that HWND, detaches unconditionally, and then verifies exact identity, bounds, and foreground state immediately before standard input; failure produces no input. Echo is restored without stealing focus after completion/error, with a shell-side timeout fallback. Echo never activates a different title match or continues after an unverified activation.

### 4. Require structured visual action proposals

The vision boundary receives the current frame, user objective, allowlisted action grammar, bounded recent summaries/actions, and optional expected outcome from the previous step. It returns a validated object containing:

- bounded scene summary;
- zero or one action burst;
- normalized targets where applicable;
- expected visible change;
- confidence and a pause/request-help reason when uncertain.

The initial grammar is limited to `move`, `click`, `scroll`, `key_press`, and bounded `key_hold`. Unicode `type_text` is implemented by the adapter contract but excluded from game-control leases until a later explicit scope enables it. Each burst has a small action count and total duration cap.

Free-form prose is never parsed into input. Invalid JSON, unknown action names, disallowed keys/buttons, out-of-range coordinates, overlong holds, or low confidence produce a non-executing decision. No alias mapping or action repair is performed.

### 5. Keep the input implementation behind an adapter

`DesktopInputAdapter` exposes validated action execution and cooperative cancellation. The first Windows implementation should use standard Windows input primitives through `ctypes`/`pywin32` where practical, while a PyAutoGUI or DirectInput-compatible implementation may be evaluated behind the same interface.

The model-visible protocol does not expose library method names. This avoids coupling safety rules to PyAutoGUI and allows later game-compatibility changes without schema churn.

One process-wide input lock prevents simultaneous control sessions or competing chat actions. The adapter checks cancellation between actions and releases held keys in `finally` paths.

### 6. Treat a control lease as a narrow policy grant

One-time confirmation remains the default for protected tools. A control lease is a separate, explicit grant created only after the user reviews:

- exact target identity and safe display title;
- allowed action types, keys, and mouse buttons;
- maximum duration, action count, and per-burst duration;
- owner connection and expiration;
- emergency-stop behavior.

The policy may bypass repeated confirmation only when every proposed action is a subset of the live lease and the same owner, target, runtime mode, and limits still match. Leases are non-transferable, non-renewing, memory-only, and revoked on stop, expiry, disconnect, target invalidation, policy-mode change, or application shutdown.

### 7. Close the loop with post-action observation

After each input burst, the session waits a bounded settle interval, captures a new frame, computes cheap frame-change metadata, and asks vision to compare the expected and visible outcome when needed. A changed frame is evidence of activity, not proof of success; the vision result supplies semantic verification.

An accepted native input dispatch is also not proof that the application processed the action. After automatic target activation and final revalidation, the runtime captures a fresh pre-input baseline so focus-rendering changes cannot be attributed to the action. If the post-action frame does not cross a conservative deterministic change floor relative to that baseline, the runtime records `effect_not_observed`, skips positive semantic verification, and requires the final assistant reply to distinguish “input dispatched” from “effect verified.” Vision cannot override this no-change gate.

No meaningful change, repeated low confidence, repeated verification failure, capture failure, or vision failure increments bounded counters and eventually pauses for the user rather than retrying indefinitely.

The default cadence is intentionally slow and sequential: one outstanding vision request and one input burst at a time. No speculative actions execute while vision is pending.

### 8. Use typed events and shared UI state

The backend emits sanitized control events through the existing connection: lease requested/granted/revoked, session started/paused/resumed/stopped/failed, frame observed, action proposed/executed/rejected, and outcome verified. Events contain bounded summaries and action metadata, never raw image/base64 content, credentials, or unrestricted text.

AgentClient parses these events into a dedicated control store. Workbench provides target, objective, lease limits, current state, last frame preview metadata, recent actions, and pause/resume/stop controls. Daily mode shows only a compact active-control indicator and a prominent stop action. Both modes share one store and one backend session.

Raw model chain-of-thought is not exposed. User-facing activity may show `scene_summary`, chosen action, confidence, expected change, and verified result.

### 9. Use feature flags and conservative defaults

Separate configuration switches gate phase-1 single-step control and phase-2 continuous sessions. Continuous sessions remain disabled unless explicitly enabled during development. Limits have conservative server-side maxima that frontend values cannot exceed.

All input capabilities are chat-only. Observer and background modes receive no input schemas and cannot acquire or inherit a lease. Compatibility mode does not silently disable control confirmation; control remains denied unless enforcing lease rules are active.

## Risks / Trade-offs

- [Cloud vision latency makes real-time games unplayable] -> Target slow games, keep one sequential action burst per frame, expose cadence metrics, and define no real-time performance claim.
- [Vision chooses the wrong coordinate or action] -> Normalize to the target client area, require confidence, allowlist actions, start with one-step confirmation, and verify every effect.
- [Windows rejects background-process foreground activation] -> Relinquish Echo foreground ownership, temporarily attach the backend input thread to the current foreground and exact target threads, detach unconditionally, verify the frozen HWND became foreground, and emit no input on failure.
- [Echo keeps foreground ownership while approval resumes execution] -> The Electron shell yields focus before sending visual approval and restores itself without focus after execution, with timeout cleanup.
- [Synthetic input is ignored by some games] -> Keep a replaceable adapter, report unsupported behavior honestly, and benchmark a windowed game before selecting an alternate backend.
- [A lease becomes a broad automation bypass] -> Bind owner, target, action subset, duration, counts, and runtime mode; never persist, transfer, renew, or inherit it.
- [Held keys remain down after failure] -> Track pressed keys, use cooperative cancellation, and release all held inputs in unconditional cleanup.
- [Emergency stop competes with model activity] -> Handle stop outside the model loop, cancel pending work, revoke the lease first, and release input before generating a natural response.
- [Screenshots expose sensitive information] -> Capture only the authorized window, keep frames in memory by default, store only bounded metadata unless debug capture is explicitly enabled, and redact Trace.
- [API cost grows with frame frequency] -> Bound rounds, cadence, image dimensions, history, retries, and session duration; surface usage metrics.
- [The control UI overwhelms daily mode] -> Keep full controls in workbench and expose only active state plus stop in daily mode.

## Migration Plan

1. Add phase-1 contracts, fakes, configuration, structured visual grounding, adapter boundary, and single-step tool while continuous control remains unavailable.
2. Validate one-step behavior on a harmless local benchmark window and one simple windowed game, including failure and cancellation paths.
3. Add lease policy, session manager, sequential loop, emergency stop, and typed events behind a disabled-by-default continuous-control flag.
4. Add workbench/daily UI, enable continuous control only in development, and run bounded manual sessions.
5. Enable by explicit operator configuration after automated and manual safety acceptance; retain immediate rollback by disabling both control flags.

Rollback disables new schemas/session creation, revokes in-memory leases, stops active sessions, releases held input, and leaves existing observation/chat behavior unchanged.

## Open Questions

- Which harmless benchmark game will serve as the first acceptance target: 2048, Minesweeper, or another slow windowed title?
- Does the configured vision provider reliably support schema-constrained JSON, or must Echo use strict JSON parsing with rejection-only fallback?
- Which Windows input backend produces reliable events in the selected benchmark without requiring elevated privileges?
- Which applications or Windows policies reject programmatic foreground activation and therefore require a different explicitly authorized compatibility mode?
- What development-only default limits should be used for lease duration, total actions, per-burst duration, and consecutive failures?
