## 1. Baseline And Characterization

- [x] 1.1 Record the current canonical tool names, registration order, and model-visible schemas in characterization tests.
- [x] 1.2 Add characterization tests for normal chat context ordering, layered memory prompts, policy prompts, optional knowledge context, and the final user message.
- [x] 1.3 Add or confirm regression tests for successful tool calls, unknown canonical names, invalid arguments, natural post-tool replies, and the five-round tool-loop limit.
- [x] 1.4 Run the complete existing test suite and record baseline pass/fail results before changing runtime behavior.

## 2. Capability Catalog

- [x] 2.1 Add validated immutable types for toolset, risk level, access category, allowed runtime mode, and confirmation intent.
- [x] 2.2 Extend `BaseTool` and `ToolRegistry` with explicit metadata registration, validation, lookup, and catalog enumeration APIs.
- [x] 2.3 Assign explicit metadata to every existing core, local-file, clipboard, window, observer, Vault, and web tool without changing canonical names or schemas.
- [x] 2.4 Add table-driven tests proving all registered tools have complete metadata and schema order/content remains behaviorally compatible.

## 3. Compatibility Policy

- [x] 3.1 Implement a policy evaluator that returns a structured decision from tool metadata and the current runtime mode.
- [x] 3.2 Integrate compatibility-mode policy evaluation immediately before registered tool execution without blocking, rewriting, retrying, or synthesizing calls.
- [x] 3.3 Emit sanitized `capability_policy` Trace events containing classification and decision fields only.
- [x] 3.4 Test that confirmation intent is audit-only in phase one and that unknown tools, invalid JSON, missing arguments, and executor failures retain their current error behavior.

## 4. Context Assembly Foundation

- [x] 4.1 Define context source types for session, memory, knowledge, skill, and policy, with skill empty and inactive in phase one.
- [x] 4.2 Implement a side-effect-free `ContextAssembler` that returns ordered model messages and bounded source diagnostics.
- [x] 4.3 Move current session, layered-memory, reinforcement-policy, and optional pre-retrieved knowledge assembly behind the new component while preserving role/content/order semantics.
- [x] 4.4 Add a temporary internal legacy/new assembly switch with legacy as the initial default and no user-history migration.
- [x] 4.5 Emit sanitized `context_assembled` Trace diagnostics with source counts, size estimates, assembly mode, and `over_budget`, without truncating or summarizing messages.
- [x] 4.6 Add parity tests for legacy and new assembly across ordinary chat, tool use, observer input, optional knowledge, empty memory, and long history.

## 5. Deployment And Verification

- [x] 5.1 Run Python compilation checks and the complete unittest suite after each deployment wave, stopping on any new regression.
- [x] 5.2 Manually verify ordinary chat, create/read/append text, Vault grounded reading, Firecrawl search/scrape, window observation, and natural post-tool responses.
- [x] 5.3 Inspect workbench Trace output and confirm policy/context events do not expose full user input, memory, Vault/web content, tool payloads, credentials, image/audio data, or base64.
- [x] 5.4 Switch the new assembler to the default only after parity and manual checks pass, while retaining the legacy rollback switch for one release cycle.
- [x] 5.5 Document phase-one verification results, known limitations, rollback switch, and the explicit decision that phase two does not start automatically.
