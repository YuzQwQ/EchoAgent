## 1. Policy enforcement

- [x] 1.1 Add enforcing capability policy decisions for allowed, confirmation-required, and runtime-mode-denied calls
- [x] 1.2 Add validated configuration for enforcing versus compatibility policy mode and confirmation timeout
- [x] 1.3 Select the configured policy during Agent initialization while preserving the compatibility rollback path
- [x] 1.4 Update policy characterization tests for default enforcement and explicit compatibility behavior

## 2. Resumable tool loop

- [x] 2.1 Introduce internal continuation and pending-confirmation data structures with random ids, owner binding, and expiry
- [x] 2.2 Refactor tool-call execution into a reusable helper without changing canonical validation or payload behavior
- [x] 2.3 Pause before a valid protected executor call and preserve all remaining calls and loop state
- [x] 2.4 Resume an approved confirmation with the frozen arguments and execute it exactly once
- [x] 2.5 Resume a denied or expired confirmation with a structured failed tool result and no executor call
- [x] 2.6 Enforce owner checks, replay rejection, pending cleanup, and disconnect cancellation
- [x] 2.7 Emit sanitized confirmation lifecycle and enforced policy Trace events
- [x] 2.8 Preserve final natural response and conversation-memory behavior after resumed execution

## 3. WebSocket protocol

- [x] 3.1 Add per-connection owner ids and forward sanitized confirmation-required events
- [x] 3.2 Validate `tool_confirmation` messages and route decisions to the Agent resume generator
- [x] 3.3 Reuse normal chunk/done/error delivery for confirmation outcomes
- [x] 3.4 Cancel connection-owned pending confirmations on WebSocket disconnect
- [x] 3.5 Add API tests for malformed, unknown, cross-owner, denied, and approved decisions

## 4. Shared desktop confirmation UI

- [x] 4.1 Add confirmation protocol types and AgentClient parsing/sending methods
- [x] 4.2 Add a Pinia confirmation store with set, resolve, and clear behavior
- [x] 4.3 Build a shared root confirmation dialog with bounded details, allow-once, deny, and Escape handling
- [x] 4.4 Wire the dialog in App so it survives daily/workbench mode switches
- [x] 4.5 Add frontend unit tests for event parsing, state transitions, and duplicate resolution protection

## 5. Verification

- [x] 5.1 Add Agent tests proving zero execution before approval and exact single execution after approval
- [x] 5.2 Add Agent tests for denial, expiry, replay, cross-owner access, disconnect, multiple protected calls, and runtime-mode denial
- [x] 5.3 Run Python compile and full unittest regression suite
- [x] 5.4 Run frontend typecheck, unit tests, production build, and Electron smoke test
- [x] 5.5 Run strict OpenSpec change and repository validation
- [x] 5.6 Record phase-four verification results and rollback limitations
