---
name: standards-project-detection
description: >-
  Runs deterministic, evidence-based stack, framework version, companion
  profile, ambiguity, conflict, and missing-profile detection for a workspace
  or monorepo subdirectory and loads only the matched engineering standards.
  Use when SessionStart context is missing/degraded, when switching monorepo
  packages, or when stack/profile selection is ambiguous.
---

# Deterministic Project Stack Detection

Follow [WORKFLOW.md](../../core/WORKFLOW.md) Sections 1.1–1.4 and [compatibility.json](../../compatibility.json) without guessing from bare file presence or prompt keywords alone.

## Procedure

1. **Locate the plugin root** (two levels above this `SKILL.md`).
2. **Run deterministic detection (read-only):**
   ```bash
   python3 <plugin-root>/scripts/diagnose_plugin.py --workspace . --mode detect --depth 1 --format json
   ```
   Pass a subdirectory path to `--workspace` when targeting a specific monorepo package.
3. **Evaluate findings before loading files:**
   - **Verified stack & versions:** Confirm each framework/version from the cited manifest/lockfile.
   - **Ambiguities:** If a manifest is generic (e.g., bare `pyproject.toml`, `pom.xml`, or non-Laravel `composer.json`), do **not** guess a framework profile; report the ambiguity and ask for clarification if it affects the task.
   - **Unsupported versions:** Flag any `unsupported_versions` entry before applying version-specific rules.
   - **Missing files:** Report any `missing_core` or `missing_profiles` entries explicitly and never fabricate standards content.
   - **Conflicts:** Report every `conflicts` entry and enforce `core/WORKFLOW.md` Section 1.4 precedence (never accept silent weakening of core invariants).
4. **Load selectively:**
   - Read `core/ENGINEERING.md`, `core/PERSONAS.md`, `core/WORKFLOW.md`, and `core/QUALITY-GATES.md` (when present).
   - Read **only** the verified `selected_profiles` (which already include resolved companions). Never load all profiles indiscriminately.
   - Read `project-profile.md` if present.

## Output

Report concisely:
- **Verified stack & versions** (with manifest evidence).
- **Primary persona** (and status: `resolved` / `ambiguous` / `unresolved`).
- **Loaded standards & companions** (`core/*`, `profiles/*` with `requiredBy`, `project-profile.md`).
- **Ambiguities, unsupported versions, missing profiles, or conflicts** (if any).
