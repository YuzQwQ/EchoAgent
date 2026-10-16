## 1. Phase 1 - Contracts And Safe Single-Step Foundations

- [x] 1.1 Add disabled-by-default single-step configuration, conservative server maxima, and a global visual-control kill switch without changing existing observation behavior.
- [x] 1.2 Define validated models for concrete window identity, normalized pointer targets, canonical input actions, bounded action bursts, visual proposals, and verification outcomes.
- [x] 1.3 Add a reusable visible-window resolver that freezes HWND, process id, exact title, client bounds, visibility/minimized state, foreground state, and DPI-aware coordinate metadata.
- [x] 1.4 Add unit tests for title selection, identity freezing, normalized coordinate conversion, foreground revalidation, changed handles/processes, minimized targets, and unsupported privilege failures.
- [x] 1.5 Define `DesktopInputAdapter` and fake adapter contracts with process-wide lock ownership, cancellation, held-input tracking, structured results, and unconditional release cleanup.
- [x] 1.6 Implement the initial Windows input adapter for bounded move, click, scroll, key press, and key hold actions without exposing native or library-specific methods to the model.
- [x] 1.7 Add validation tests for allowed/denied keys, buttons, coordinates, click counts, scroll distances, hold duration, burst totals, lock contention, cancellation, and held-key release.

## 2. Phase 1 - Visual Proposal, Confirmed Execution, And Verification

- [x] 2.1 Add a schema-constrained visual grounding request containing one current frame, objective, effective allowlist, bounded recent context, and no raw reasoning request.
- [x] 2.2 Implement strict structured-response validation that rejects prose-only output, aliases, malformed JSON, unknown actions, unsafe parameters, low confidence, and over-limit bursts without repair.
- [x] 2.3 Add `propose_window_action` as a canonical chat-only operation that captures the authorized visible window, requests one structured proposal, and stores a short-lived owner-bound frozen proposal with no input execution.
- [x] 2.4 Add `execute_window_action` as a canonical high-risk chat-only operation that accepts only an opaque proposal id, resolves the frozen target/action preview, and uses existing one-time confirmation before execution.
- [x] 2.5 Revalidate proposal owner, expiration, target identity, foreground state, action scope, coordinates, and feature flags immediately before the adapter executes exactly once.
- [x] 2.6 Capture a bounded post-action frame, compute frame-change metadata, request semantic expected-change verification, and return a natural success/failure summary through the existing tool loop.
- [x] 2.7 Emit sanitized proposal, confirmation, execution, verification, timing, rejection, and error Trace events without raw screenshots, prompts, typed content, or chain-of-thought.
- [x] 2.8 Add fake-vision/fake-input tests covering successful single steps, no-action decisions, bad schemas, denied/expired/replayed proposals, target changes, adapter errors, cancellation, unchanged frames, and semantic verification failure.
- [x] 2.10 Replace manual foreground restoration with bounded automatic activation of the exact frozen HWND, followed by foreground revalidation and focused no-input-on-failure tests.
- [x] 2.11 Add a deterministic post-action change floor and truthful result contract so accepted input dispatch cannot be reported as an application effect without observable evidence.
- [x] 2.12 Add an Electron visual-execution focus handoff that yields Echo focus before approval reaches the backend and restores the shell without stealing focus on every terminal path.
- [x] 2.13 Make exact-target activation reliable from the long-lived backend by temporarily attaching foreground and target input threads, unconditionally detaching them, and verifying actual foreground ownership before input.
- [x] 2.14 Tighten the tool-selection contract so visual follow-ups create a fresh standard tool chain in the current response instead of ending with prose that only announces a future observation or action.
- [x] 2.15 Retain a bounded names-only discovered-tool cache per foreground WebSocket connection so visual follow-ups can directly see previously discovered canonical schemas, with disconnect cleanup and no retained authorization.
- [ ] 2.9 Run a manual harmless-window test and one slow windowed-game benchmark, recording coordinate accuracy, input acceptance, end-to-end latency, and all failures before approving phase 2.

## 3. Phase 2 - Scoped Lease Policy And Continuous Session Runtime

- [x] 3.1 Add memory-only lease request/grant/revocation models bound to owner, exact window identity, runtime mode, actions, keys/buttons, duration, action/cycle counts, and expiration.
- [x] 3.2 Extend policy evaluation so only a complete live lease match can bypass another one-time input confirmation, while ordinary protected tools retain exact single-use confirmation.
- [x] 3.3 Add dedicated lease confirmation events and resolution handling that display effective scope, reject malformed/mismatched decisions, and never create a lease on denial, expiry, disconnect, or compatibility mode.
- [x] 3.4 Implement `VisualWindowControlManager` with one active input owner and validated lifecycle transitions for awaiting confirmation, running, paused, stopping, stopped, completed, and failed.
- [x] 3.5 Add canonical chat-only start, status, pause, resume, and stop operations; keep every control schema absent from observer and background registries and Tool Search results.
- [x] 3.6 Implement the sequential capture-ground-execute-settle-recapture-verify loop with one outstanding vision request and one input burst at a time.
- [x] 3.7 Enforce lease duration, action/cycle counts, cadence, frame dimensions, history, retries, consecutive low-confidence/invalid/no-change/verification-failure limits, and API-cost bounds.
- [x] 3.8 Implement stop-first revocation, cooperative cancellation, target/focus invalidation pause, owner-disconnect cleanup, application-shutdown cleanup, and global emergency-stop handling outside the model loop.
- [x] 3.9 Add ordered sanitized session events for lease, lifecycle, observation, proposal, action, verification, limits, pause reasons, stop, completion, and failure through the existing connection.
- [x] 3.10 Add concurrency and lifecycle tests for lease subset matching, non-transferability, expiry, replay, reconnect, invalid transitions, stop/action races, focus changes, lock contention, retry limits, and unconditional input release.
- [ ] 3.11 Run bounded development sessions against the phase-1 benchmark and approve phase 3 only if stop latency, target isolation, action limits, and failure pauses meet the spec.

## 4. Phase 3 - Typed Desktop Experience And Observability

- [x] 4.1 Extend AgentClient with explicit lease and control-event types, malformed-event diagnostics, and no additional WebSocket connection.
- [x] 4.2 Add a dedicated ControlStore for pending lease scope, active session snapshot, recent bounded activity, valid mutations, disconnect handling, and shared daily/workbench state.
- [x] 4.3 Add a shared lease confirmation surface that clearly lists target, allowed inputs, effective limits, expiration, emergency stop, approve/deny actions, and Escape-as-denial behavior.
- [x] 4.4 Add a workbench control panel for target selection, objective, effective scope, lifecycle, bounded last observation/action/outcome, recent activity, and state-valid start/pause/resume/stop controls.
- [x] 4.5 Add a compact daily-mode active-control indicator and accessible stop command that preserve Live2D prominence and remain available while switching modes.
- [x] 4.6 Add restrained semantic transitions, keyboard/focus behavior, reduced-motion handling, responsive bounds, bounded previews, and redacted copy behavior for control activity.
- [x] 4.7 Add frontend store/component tests for event parsing, lease review, mode switching, disconnect, malformed payloads, valid controls, stop availability, bounded rendering, and reduced motion.
- [x] 4.8 Extend Electron smoke coverage for active control across daily/workbench, persistent stop availability, lease-dialog mode switching, and safe cleanup on window close.

## 5. Final Verification, Rollback, And Development Release Readiness

- [ ] 5.1 Run Python compilation and the full backend unit-test suite, including fake vision/input/session timing tests with deterministic cancellation.
- [ ] 5.2 Run frontend typecheck, lint, formatting, unit tests, renderer build, and Electron smoke tests with no new errors.
- [ ] 5.3 Perform a security review of target identity, policy/lease matching, owner isolation, confirmation preview, prohibited inputs, sensitive Trace fields, emergency stop, and shutdown cleanup.
- [ ] 5.4 Perform manual acceptance on the selected slow game for single-step and bounded continuous control, documenting latency, coordinate accuracy, unsupported inputs, pause reasons, and known limitations.
- [ ] 5.5 Verify rollback by disabling visual-control flags during an active development session and confirming lease revocation, input release, schema/session denial, and unaffected chat/observation behavior.
- [ ] 5.6 Update operator configuration examples and development documentation without enabling continuous control by default or including credentials and captured private frames.
- [ ] 5.7 Rebuild the launcher executable only after all three phase gates pass; do not commit, tag, or publish unless the user explicitly requests it.
