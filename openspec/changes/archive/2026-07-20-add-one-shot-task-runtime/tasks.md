## 1. Runtime configuration and isolation

- [x] 1.1 Add validated task enablement, worker, retention, prompt, result, and context-budget configuration
- [x] 1.2 Add an in-memory MemoryManager implementation that never reads or writes conversation files
- [x] 1.3 Allow EchoAgent construction with injected memory, runtime mode, and context budget without changing chat defaults
- [x] 1.4 Filter tool registration by the Agent runtime mode while preserving the chat registry order and schemas
- [x] 1.5 Mark the selected phase-5A read tools as background-capable and keep write/control tools chat-only
- [x] 1.6 Add isolation and exact background-tool-catalog characterization tests

## 2. One-shot task manager

- [x] 2.1 Add task status, public snapshot, internal execution, and structured task error models
- [x] 2.2 Implement bounded task creation, validation, timestamps, ordering, and terminal-record eviction
- [x] 2.3 Run each task through an isolated background EchoAgent in a bounded ThreadPoolExecutor
- [x] 2.4 Capture bounded activity and final natural-language results without writing main conversation history
- [x] 2.5 Implement failed execution transitions with sanitized bounded errors
- [x] 2.6 Implement cooperative cancellation for queued and running tasks and discard late worker output
- [x] 2.7 Implement waiting-confirmation state and exact resume through the task-owned confirmation id
- [x] 2.8 Cancel task-owned pending confirmations when a waiting task is cancelled
- [x] 2.9 Add manager shutdown behavior that rejects new work and cancels queued futures

## 3. Task REST API

- [x] 3.1 Add typed create and confirmation request models
- [x] 3.2 Add read-authorized list and detail endpoints
- [x] 3.3 Add admin-authorized create, cancel, and confirmation endpoints
- [x] 3.4 Map task validation, missing-state, conflict, and disabled errors to stable HTTP responses
- [x] 3.5 Add API tests for authorization, creation, polling, cancellation, confirmation, and errors

## 4. Workbench task experience

- [x] 4.1 Add task protocol types and authenticated REST service functions
- [x] 4.2 Add a Pinia task store with bounded polling, mutation locks, errors, and lifecycle cleanup
- [x] 4.3 Add a workbench task navigation entry and task count/status indicator
- [x] 4.4 Build the multiline task creation surface with title, prompt, validation, and preserved failed drafts
- [x] 4.5 Build task rows for queued, running, waiting, completed, failed, and cancelled states
- [x] 4.6 Add cancel and confirmation controls that prevent duplicate requests
- [x] 4.7 Add frontend tests for service authorization, store polling/mutations, and task-view rendering

## 5. Verification

- [x] 5.1 Run Python compilation and the full unittest regression suite
- [x] 5.2 Run frontend typecheck, unit tests, lint, formatting, and production build
- [x] 5.3 Run Electron smoke verification for daily/workbench shell behavior
- [x] 5.4 Run strict OpenSpec change and repository validation
- [x] 5.5 Record phase-5A verification results, rollback switch, and known runtime-only limitations

## Verification record

- Verified on 2026-07-20 with Python compileall and all 153 discovered unittest cases.
- Verified frontend TypeScript, 17 Vitest cases, ESLint, Prettier, and the production renderer build.
- Verified the Electron daily/workbench shell smoke test.
- Verified this change and all repository OpenSpec items in strict mode: 14 passed, 0 failed.
- Rollback: set `ECHO_TASKS_ENABLED=false` and restart the backend to reject task runtime operations without changing chat behavior.
- Phase-5A limits: task records are process-local, cancellation is cooperative, polling exists only while the task view is mounted, and there is no delegation tool, scheduling, retry, persistence, or restart recovery.
- The renderer build retains the existing Vite warnings for non-module Live2D library scripts; the build still succeeds.
