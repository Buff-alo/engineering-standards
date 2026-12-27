# Gemini CLI & Antigravity Integration

This adapter connects `engineering-standards` to Gemini CLI and Antigravity without duplicating the rules in `core/` or `profiles/`.

## Recommended: Install as a Native Antigravity Plugin

This repository is a native Google Antigravity plugin (with zero duplicated rules). Install it directly from GitHub:

```bash
agy plugin install https://github.com/Buff-alo/engineering-standards
```

The plugin ships:
- A minimal always-on constitution (`rules/AGENTS.md`, ≤ 4 KB) anchoring core invariants, precedence, honest verification, and explicit missing/ambiguous/conflict reporting.
- A machine-validated compatibility contract (`compatibility.json`) synced with `VERSION`, `plugin.json`, and `core/*.md`.
- Two read-only, recursion-guarded lifecycle hooks (`hooks.json` + `hooks/`): `SessionStart` (`standards-session-detect`) for deterministic evidence-based stack/companion detection, and `PreToolUse` (`standards-safety-guard`) for static `force_ask` confirmation prompts. Both hooks fail visibly on errors without echoing secrets or writing state files.
- Seven narrowly scoped skills: `standards-project-detection`, `standards-planning`, `standards-review`, `standards-verification`, `standards-diagnostics`, `standards-init-project`, and `standards-versioning`.
- Four strictly read-only role specialist agents (uniform 7-section contracts): `standards-architect`, `standards-backend-reviewer`, `standards-devsecops-reviewer`, and `standards-quality-reviewer`.
- Read-only diagnostics CLI (`scripts/diagnose_plugin.py`) and a two-tier 8-scenario acceptance test suite (`scripts/test_acceptance.py` offline in CI; `scripts/run_live_acceptance.py` opt-in via Antigravity CLI).

## Option 1: Global Setup (`~/.gemini/GEMINI.md`)

Clone or check out `engineering-standards` to a stable path on your machine (for example, `~/Workspace/engineering-standards`), then point `~/.gemini/GEMINI.md` to it:

```markdown
# Global Engineering Standards

Read and follow the universal standards from `~/Workspace/engineering-standards/core/`:
- `ENGINEERING.md`
- `PERSONAS.md`
- `WORKFLOW.md`
- `QUALITY-GATES.md`

Select and read only the applicable stack profiles in `~/Workspace/engineering-standards/profiles/` based on the repository you are inspecting.
```

If using Gemini CLI with `@import` support, you can import the core files directly using paths relative to `~/.gemini/` or your workspace.

## Option 2: Per-Project Setup

Copy [templates/GEMINI.md](../../templates/GEMINI.md) to your project root as `GEMINI.md` and list only the profiles your project uses. Optionally pair it with [templates/project-profile.md](../../templates/project-profile.md) for project-specific versions, commands, and overrides.

## Maintenance

- Never edit rules inside `GEMINI.md` when the rule belongs in `core/` or `profiles/`.
- Keep `GEMINI.md` limited to discovery pointers, profile composition, and Gemini-specific tool behavior.
