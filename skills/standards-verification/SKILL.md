---
name: standards-verification
description: >-
  Executes applicable, verified quality-gate commands (tests, type checks,
  linting, builds, security/schema checks) and produces an honest,
  evidence-based completion report distinguishing passed, failed, skipped, and
  blocked checks. Use after implementing changes or before merging/releasing.
---

# Quality Gate Verification & Honest Reporting

Execute verification proportional to risk following [QUALITY-GATES.md](../../core/QUALITY-GATES.md). Never fabricate command output or mark unrun checks as passing.

## Procedure

1. **Discover configured gates (never invent commands):**
   Run `python3 <plugin-root>/scripts/diagnose_plugin.py --workspace . --format json` (or inspect `project-profile.md`, manifests, `Makefile`, and CI workflows directly) to list verified commands.
2. **Execute applicable gates sequentially:**
   1. Focused tests for the changed behavior.
   2. Relevant broader unit/integration tests.
   3. Static analysis and type checks.
   4. Formatting and linting.
   5. Build or packaging checks.
   6. Migration, schema, or repository/plugin validators.
   7. Security/dependency checks when relevant to the change.
   Avoid destructive or unrelated commands merely to satisfy a checklist.
3. **Classify every check honestly:**
   - `passed` — executed with exit code `0` and verified output.
   - `failed` — executed with non-zero exit code (include concise failure summary).
   - `skipped` — intentionally not run because inapplicable (state why).
   - `blocked` — could not run due to missing tools, credentials, network, or environment limits (state exact blocker).
4. **Surface hook/environment degradations:** If any hook reported a degraded check or missing dependency, include it in Limitations.

## Output Format

- **Implemented:** Concise summary of changes and rationale (when reporting implementation work).
- **Verification Table:** Exact command | Status (`passed` / `failed` / `skipped` / `blocked`) | Concise result.
- **Limitations:** Unverified behavior, blocked checks, degraded hooks, or known risks.
- **Operational Notes:** Required configuration, migrations, or rollout steps (if any).
