# Phase Four Verification

## Scope

Phase four promotes canonical tool capability metadata from audit-only classification to an enforced pre-execution confirmation boundary. It adds resumable tool-loop state, connection-bound one-time approvals, a dedicated WebSocket protocol, and a shared daily/workbench confirmation dialog without changing tool schemas or executors.

## Protected Behavior

- `write_text_file`, `read_clipboard`, `screenshot_window`, and `observe_window` now pause before execution because their existing metadata declares `requires_confirmation=True`.
- Approval executes the frozen canonical call and arguments once, then resumes the original messages and tool loop.
- Denial, expiry, replay, cross-owner access, disconnect cleanup, invalid protocol data, and undeclared runtime modes do not execute the protected tool.
- Multiple protected calls in one assistant response are confirmed serially.
- Confirmation requests expose only bounded tool metadata and optional `path` or `window_title`; content and complete arguments remain server-side.
- `ECHO_TOOL_POLICY_MODE=compatibility` remains the explicit audit-only rollback path. The default is `enforce`.

## Automated Results

- Python compilation: passed for configuration, API, Agent, policy, confirmation state, and new tests.
- Python unittest discovery: `141 passed`, `1 skipped`.
- Frontend Vitest: `12 passed` across `4` files.
- Frontend typecheck: passed.
- Frontend ESLint: passed with zero warnings.
- Frontend Prettier check: passed.
- Renderer production build: passed; Vite retained the existing warnings for non-module Live2D library scripts.
- Electron smoke: passed at daily `381x601` and workbench `961x721`.
- OpenSpec strict validation: `13 passed`, `0 failed` including this change.

## Rollback And Limitations

- Pending confirmations are intentionally in memory only. Process restart or owner disconnect discards them without execution.
- Approval is per call; there is no permanent, directory-wide, or session-wide authorization.
- A resumed confirmation response uses the existing text `chunk/done` protocol but does not restart the optional TTS queue for that response in this phase.
- The dialog describes expiration but does not show a live countdown; a late decision is rejected as `confirmation_expired`.
- No Git commit, tag, release build, OpenSpec sync, or archive is part of this implementation turn.

## Phase Boundary

Phase four is complete on its own implementation and verification criteria. Phase five task delegation and background execution remain separate work and require a new OpenSpec change plus explicit user direction.

