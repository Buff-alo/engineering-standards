---
name: standards-quality-review
description: >-
  Executes a severity-ranked code, diff, or PR review and produces an honest,
  evidence-based verification and completion report aligned with
  core/QUALITY-GATES.md and core/ENGINEERING.md. Use before merging, after
  implementing changes, or when asked to review changes against quality gates.
---

# Quality Gate Review & Completion Report

Review changes strictly against [ENGINEERING.md](../../core/ENGINEERING.md), [QUALITY-GATES.md](../../core/QUALITY-GATES.md), and the matched stack profiles. Do **not** modify source files unless explicitly asked to fix findings.

## Procedure

1. **Determine scope:**
   - Use the user-specified files, commit range, or PR scope.
   - Otherwise inspect the working tree (`git status`, `git diff`) or diff against the repository's default branch.
2. **Load applicable standards:** Ensure `core/ENGINEERING.md`, `core/QUALITY-GATES.md`, and matched `profiles/*.md` (plus `project-profile.md` if present) are loaded via `standards-detect-stack`.
3. **Audit changed behavior by risk:**
   - **Security & privacy:** AuthN/AuthZ boundaries, tenant isolation, input validation, injection risks, secret exposure.
   - **Data integrity & concurrency:** Transactions, locking, idempotency, race conditions, migrations, rollback safety.
   - **Correctness & edge cases:** Failure paths, retries, timeouts, contract drift, unintended behavioral changes.
   - **Tests & verification:** Regression tests for bug fixes, meaningful assertions (not mocked-away internals), determinism.
   - **Standards & overrides:** Confirm no silent weakening of `core/WORKFLOW.md` Section 1.4 invariants.
4. **Verify honestly (read/check only when reviewing):**
   - Run only non-destructive, relevant verification commands if requested or safe in the current task.
   - Clearly distinguish checks that **passed**, **failed**, were **skipped**, or **could not run**. Never fabricate results.

## Output Format

1. **Findings (ordered by severity: Critical, High, Medium, Low):**
   - File path and line range, concrete defect/risk, violated standard, and recommended fix.
2. **Verification Status:**
   - Exact command, status (`passed` / `failed` / `skipped` / `blocked`), and concise result.
3. **Completion Report** (when reviewing completed implementation work):
   - **Implemented:** What changed and why.
   - **Verification:** Checks actually executed and results.
   - **Limitations:** Unverified behavior, blocked checks, or unresolved risks.
   - **Operational notes:** Required migrations, config, or rollout steps (if any).
