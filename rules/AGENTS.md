# Engineering Standards (Minimal Constitution)

This workspace uses the `engineering-standards` Antigravity plugin. Detailed technology rules live in `core/` and `profiles/`; load them progressively rather than duplicating them here.

## 1. Purpose & Progressive Loading

- At session start, the read-only `standards-session-detect` hook resolves `core/ENGINEERING.md`, `core/PERSONAS.md`, `core/WORKFLOW.md`, `core/QUALITY-GATES.md`, matched `profiles/*.md` (with companions), and any workspace `project-profile.md`.
- Read those resolved files before substantial design, implementation, or review work.
- If `SessionStart` context is absent, degraded, or inspecting a subdirectory/monorepo, run `standards-project-detection` (or `standards-diagnostics`).
- Never load all stack profiles indiscriminately. Always verify frameworks and versions from manifests and lockfiles.

## 2. Non-Negotiable Core Invariants

These invariants hold even if hooks are disabled, degraded, or fail:

- Inspect existing code, manifests, and lockfiles before changing behavior.
- Never invent APIs, dependencies, configuration keys, command outputs, or test results.
- Never expose credentials, private keys, access tokens, or sensitive production data.
- Never silently weaken authentication, authorization, input validation, concurrency guards, data integrity, or tests to make a change pass.
- Preserve existing behavior unless explicitly asked to change it, and explain material assumptions, trade-offs, and limitations.

## 3. Precedence & Override Boundary

Resolve conflicts in this order:

1. Platform/safety constraints and **non-negotiable core invariants** above.
2. Explicit task requirements within those constraints.
3. Workspace contracts (`project-profile.md`, local `AGENTS.md`/`GEMINI.md`) for specialization (versions, tooling, commands, architecture defaults).
4. Universal standards and workflows in `core/`.
5. Applicable stack profiles in `profiles/` and documented project conventions.
6. General engineering preferences.

Project contracts **MUST NOT silently weaken** core security, privacy, authorization, data-integrity, or verification-honesty invariants. Flag any attempted override as a conflict and refuse it unless documented with explicit risk assessment and compensating controls.

## 4. Missing, Ambiguous, Unsupported & Conflicting Standards

- Never guess a framework profile from bare file presence (e.g., generic `pyproject.toml`, `pom.xml`, or `composer.json`). Report ambiguity and ask for clarification or inspect further.
- If a required `core/` or `profiles/` file is missing, report it explicitly and do **not** fabricate standards.
- If a detected framework version falls outside the profile's supported range, report the incompatibility before applying version-specific rules.
- If hook output reports a degraded check or missing dependency, surface that degradation honestly—never treat it as a passing check.

## 5. Honest Verification & Reporting

Never claim tests, builds, migrations, or deployments passed unless actually executed and checked. Report what changed, checks actually executed (`passed` / `failed` / `skipped` / `blocked`), unverified limitations, and operational notes.

## 6. Plugin Capabilities

- **Skills:** `standards-project-detection`, `standards-planning`, `standards-review`, `standards-verification`, `standards-diagnostics`, `standards-init-project`, `standards-versioning`
- **Read-only specialist agents:** `standards-architect`, `standards-backend-reviewer`, `standards-devsecops-reviewer`, `standards-quality-reviewer`
