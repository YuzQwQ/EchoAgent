---
name: grill-me
description: Relentlessly pressure-test an Echo feature idea, architecture, OpenSpec change, implementation plan, or release decision through focused questions. Use only when the user explicitly asks to grill, challenge, interrogate, pressure-test, or stress-test a plan or design before implementation; do not trigger during ordinary planning or implementation.
---

# Grill Me

Turn a plausible plan into a decision-ready one by exposing hidden assumptions, unclear boundaries, and unverifiable claims. Keep the session demanding but constructive.

## Establish Context

1. Identify the proposal or decision being tested.
2. Read relevant repository files and existing OpenSpec artifacts before asking questions whose answers can be discovered locally.
3. State the current understanding in no more than three sentences.
4. Ask for the missing artifact only when there is no concrete proposal to examine.

Do not edit code, configuration, or OpenSpec artifacts during the interview. Only write artifacts afterward when the user explicitly asks.

## Run The Interview

Ask one high-leverage question at a time. Let each answer determine the next question instead of presenting a generic questionnaire.

Probe these areas as applicable:

- Goal: What user or engineering outcome proves this is worth building?
- Scope: What is explicitly included, excluded, and deferred?
- Workflow: What happens from the user's first action through completion or recovery?
- Contracts: Which APIs, events, state transitions, and ownership boundaries change?
- Failure: What happens on malformed input, unavailable dependencies, partial success, timeout, restart, or cancellation?
- Safety: What data, permissions, irreversible actions, or trust boundaries are involved?
- Compatibility: What existing behavior, migration path, or rollback switch must remain intact?
- Evidence: Which automated and manual checks prove each important claim?
- Cost: Is the complexity proportional to the current product need?

Challenge vague answers with a concrete counterexample. Separate actual blockers from preferences and future possibilities. Do not manufacture objections after the important uncertainties are resolved.

## Maintain The Decision Ledger

Track conclusions while interviewing:

- Confirmed decisions
- Unresolved questions
- Risks and mitigations
- Explicit non-goals
- Deferred follow-ups

Revisit contradictions as soon as they appear. Do not silently choose on the user's behalf when the choice materially affects behavior, safety, or scope.

## Stop Conditions

Stop when any of these is true:

- The user ends the interview.
- The proposal has clear boundaries, behavior, failure handling, and verification evidence with no unresolved high-risk decision.
- A blocking decision requires information unavailable to both the repository and the user at this time.

Do not continue merely to make the session feel exhaustive.

## Deliver The Result

Return a concise decision record in the user's language:

```markdown
## Refined Goal
## Confirmed Decisions
## Risks And Mitigations
## Non-Goals
## Open Questions
## Recommended Next Step
```

When the result is ready for OpenSpec, recommend either creating a new change or updating the named existing change. Invoke the corresponding OpenSpec skill only after the user asks to record it.
