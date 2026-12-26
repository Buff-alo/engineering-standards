# Engineering Standards (Always-On Anchor)

This workspace uses the `engineering-standards` Antigravity plugin. To respect context budgets, this rule stays compact and points to the canonical standards under the plugin root rather than duplicating them.

## 1. Progressive Standards Loading

- At session start, the `standards-session-detect` hook injects the resolved paths to `core/ENGINEERING.md`, `core/PERSONAS.md`, `core/WORKFLOW.md`, `core/QUALITY-GATES.md`, only the matching `profiles/*.md` files (including companions), and any workspace `project-profile.md`.
- Read the injected `core/` and applicable `profiles/` files before substantial design, implementation, or review work.
- If no `SessionStart` message is present, run the `standards-detect-stack` skill to inspect repository manifests and resolve the applicable profile paths.
- Never load all stack profiles indiscriminately. Verify versions from repository manifests and lockfiles (`package.json`, `pyproject.toml`, `composer.json`, `Cargo.toml`, `pom.xml`, `build.gradle*`, `tauri.conf.json`).

## 2. Non-Negotiable Core Invariants

These invariants remain active even if lifecycle hooks are disabled or fail open:

- Inspect existing code, manifests, and lockfiles before changing behavior.
- Never invent APIs, dependencies, configuration keys, command outputs, or test results.
- Never claim tests, builds, migrations, or deployments passed unless actually executed and checked.
- Never expose credentials, private keys, access tokens, or sensitive production data.
- Never silently weaken authentication, authorization, input validation, concurrency guards, data integrity, or tests to make a change pass.
- Preserve existing behavior unless explicitly asked to change it, and explain material assumptions, trade-offs, and unverified limitations.

## 3. Precedence & Override Boundary

Resolve conflicting instructions in this order:

1. Platform/safety constraints and **non-negotiable core invariants** above.
2. Explicit task requirements within those constraints.
3. Repository contracts (e.g., `project-profile.md`, local `AGENTS.md`/`GEMINI.md`) for project specialization (versions, tooling, commands, architecture defaults).
4. Universal standards and workflows in `core/`.
5. Applicable stack profiles in `profiles/` and documented project conventions.
6. General engineering preferences.

Project contracts may specialize tooling, versions, and stack defaults, **but MUST NOT silently weaken core security, privacy, authorization, data-integrity, safety, or verification-honesty invariants.** Any intentional exception requires explicit risk assessment and compensating controls.

## 4. Plugin Capabilities

- **Skills:** `standards-detect-stack`, `standards-init-project`, `standards-quality-review`, `standards-architecture-plan`, `standards-versioning`
- **Subagents:** `standards-backend-architect`, `standards-frontend-architect`, `standards-systems-architect`, `standards-devsecops-reviewer`, `standards-ai-systems-engineer`
- **Completion reporting:** Report what changed, checks actually executed and their results, unverified limitations, and operational notes.
