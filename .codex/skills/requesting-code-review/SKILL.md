---
name: requesting-code-review
description: Review Echo code changes against requirements and repository conventions. Use when the user explicitly asks for a code review, after a substantial or high-risk implementation, or immediately before a user-requested commit; do not create commits, branches, or pull requests unless the user explicitly asks.
---

# Requesting Code Review

Run an evidence-based review to catch correctness, regression, safety, and test gaps before they compound. Use an independent reviewer when that capability is available; otherwise perform the same review directly.

## Establish The Review Contract

1. Read the user request and repository instructions.
2. Read the active OpenSpec change when one exists. Treat it as the source of truth for scope and acceptance criteria.
3. Inspect the working tree without changing it:

```bash
git status --short
git diff --stat
git diff
```

Use commit SHAs only for an explicitly commit-based review. Never create a commit to obtain a review boundary.

## Run The Review

When an independent reviewer capability is available, provide it [code-reviewer.md](code-reviewer.md), the requirements, and the focused diff or file set. Do not pass unrelated conversation history.

When no reviewer capability is available, apply the same checklist directly.

Prioritize:

1. Behavioral bugs and regressions
2. Safety, privacy, authorization, and destructive-operation risks
3. Broken contracts, state transitions, and error handling
4. Missing or inadequate tests
5. Maintainability issues that materially raise future risk

Do not inflate stylistic preferences into findings. Verify suspected issues against the surrounding code before reporting them.

## Report Findings

Lead with findings ordered by severity. Give each finding a concise title, explanation, and tight file/line reference. Then list open questions or assumptions, followed by a brief summary.

If no findings remain, say so clearly and name any residual test gap or unverified behavior.

## Act On Feedback

- Fix critical and important findings before declaring the work complete.
- Validate fixes with focused tests and then the appropriate regression suite.
- Push back on an incorrect finding with concrete code or test evidence.
- Do not commit, merge, push, or open a pull request unless the user explicitly asks.
