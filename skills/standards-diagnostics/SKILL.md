---
name: standards-diagnostics
description: >-
  Runs read-only plugin and workspace diagnostics reporting plugin version,
  standards version, compatibility status, detected stack, primary persona,
  core documents, selected/missing profiles, companion resolution, hook
  configuration status, and applicable quality gates. Use when debugging
  plugin behavior, profile selection, hooks, or version sync.
---

# Plugin & Workspace Diagnostics

Run the canonical read-only diagnostics CLI to inspect the exact state seen by the plugin without guessing or modifying files.

## Procedure

1. **Locate the plugin root** (two levels above this `SKILL.md`).
2. **Run diagnostics (read-only):**
   ```bash
   python3 <plugin-root>/scripts/diagnose_plugin.py --workspace . --mode diagnostics --depth 1 --format text
   ```
   Use `--format json` when structured inspection or automation is needed.
3. **Verify all 10 diagnostic fields are addressed in your summary:**
   1. Plugin version (and sync status against `VERSION`).
   2. Standards version & minimum Antigravity compatibility.
   3. Detected project stack (verified evidence, ambiguities, unsupported versions).
   4. Selected primary persona (and resolution status).
   5. Core documents (`present` / `missing`).
   6. Selected profiles (with triggering manifests).
   7. Missing profiles (explicitly flagged—never fabricated).
   8. Companion profile resolution (`companion <- requiredBy`).
   9. Hook configuration status (events, enabled state, script presence, timeout bounds).
   10. Applicable quality gates (verified commands vs. `not configured`).
4. **Highlight actionable issues:** Call out any `degraded` or `incompatible` status, version drift, hook issue, missing file, ambiguity, unsupported version, or conflict.

## Rules

- Read-only: do not modify repository files or run project test commands from this skill.
- Never echo secrets or environment variables in diagnostics output.
