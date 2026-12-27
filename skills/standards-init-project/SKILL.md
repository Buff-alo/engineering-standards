---
name: standards-init-project
description: >-
  Scaffolds a repository-specific project-profile.md (and optional starter
  AGENTS.md, GEMINI.md, or CLAUDE.md) populated with verified runtime versions,
  authoritative commands, and compliant override boundaries. Use when onboarding
  a repository to engineering-standards or creating a project-profile.md.
---

# Initialize Project Standards Profile

Use the canonical templates in [templates/](../../templates/) while preserving the override boundaries defined in [WORKFLOW.md](../../core/WORKFLOW.md) Section 1.4.

## Procedure

1. **Detect verified stack and versions:** Run the `standards-project-detection` workflow first to inspect manifests, lockfiles, CI configs, and existing test/lint/build scripts. Never guess versions or commands.
2. **Check for existing files before writing:**
   - Look for an existing `project-profile.md`, `AGENTS.md`, `GEMINI.md`, or `CLAUDE.md`.
   - Never overwrite existing instructions silently; propose a focused diff or confirm with the user first.
3. **Scaffold `project-profile.md`:**
   - Base it on [templates/project-profile.md](../../templates/project-profile.md).
   - Populate:
     - Verified project name, standards version (from plugin `VERSION`), primary persona from `core/PERSONAS.md`, and matched `profiles/*.md` paths.
     - Verified runtimes, package managers, frameworks, databases, and caches.
     - Authoritative verification commands directly from manifests, Makefiles, or CI workflows.
     - Any known local conventions or deviations, preserving the **non-negotiable core invariants** boundary statement verbatim.
4. **Optionally scaffold starter tool files (only when requested):**
   - `AGENTS.md` from [templates/AGENTS.md](../../templates/AGENTS.md)
   - `GEMINI.md` from [templates/GEMINI.md](../../templates/GEMINI.md)
   - `CLAUDE.md` from [templates/CLAUDE.md](../../templates/CLAUDE.md)
5. **Validate:**
   - Re-read the generated file(s) to confirm no placeholder `<...>` values remain for verified facts, and mark genuinely unknown items explicitly as `TBD` for the user to confirm.
   - Verify no secrets, tokens, or machine-local home paths were written into the committed profile.

## Output

Summarize the file(s) created or updated, any `TBD` items requiring user input, and the verification commands captured.
