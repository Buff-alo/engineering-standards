---
name: standards-review
description: >-
  Performs a read-only, severity-ranked code, diff, or PR review covering
  architecture, security, concurrency, data integrity, maintainability, and
  applicable stack profile compliance. Use when auditing code or diffs without
  modifying files or claiming test execution.
---

# Standards Code & Architecture Review (Read-Only)

Audit changes against [ENGINEERING.md](../../core/ENGINEERING.md) and only the matched stack profiles. **Do not modify source files** unless the user explicitly asks to implement fixes. Use `standards-verification` separately to execute quality gates.

## Procedure

1. **Determine scope:** Use user-specified files, commit range, or PR diff; otherwise inspect `git status` and `git diff`.
2. **Load only applicable standards:** Ensure `core/ENGINEERING.md` and the verified stack profiles (via `standards-project-detection`) are loaded, plus `project-profile.md` if present.
3. **Audit by risk:**
   - **Architecture & maintainability:** Boundaries, coupling, error handling, unnecessary abstractions.
   - **Security & privacy:** AuthN/AuthZ, IDOR/tenant isolation, input validation, injection, secret exposure.
   - **Data integrity & concurrency:** Transactions, locking, idempotency, races, migration safety.
   - **Profile compliance:** Rules specific to the verified framework/version (flag unsupported versions instead of misapplying rules).
   - **Test adequacy:** Missing regression tests, brittle mocks, untested failure/auth boundaries.
   - **Invariant overrides:** Confirm no local contract or diff silently weakens `core/WORKFLOW.md` Section 1.4 invariants.
4. **Separate confirmed defects from concerns:** Reference exact file paths and line numbers. Never claim tests passed unless `standards-verification` actually ran them.

## Output Format

1. **Findings** ordered by severity (`Critical`, `High`, `Medium`, `Low`): file/line, concrete defect or risk, violated standard, remediation.
2. **Open Questions & Unverified Areas:** Behavior requiring runtime verification or clarification (point to `standards-verification` for command execution).
