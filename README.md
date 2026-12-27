# engineering-standards

A modular, version-controlled engineering standards framework for AI-assisted software development.

Instead of scattering duplicated prompt instructions across individual tools, `engineering-standards` separates **universal engineering standards** (`core/`) and **technology stack profiles** (`profiles/`) from **AI coding assistant adapters** (`integrations/`).

---

## Architecture at a Glance

| Layer | Purpose | Examples |
|---|---|---|
| **Core** (`core/`) | Tool-agnostic principles, personas, workflows, quality gates | `ENGINEERING.md`, `PERSONAS.md`, `WORKFLOW.md`, `QUALITY-GATES.md` |
| **Profiles** (`profiles/`) | Stack-specific architecture, security, concurrency, and testing rules | `backend/python-backend.md`, `frontend/nextjs.md`, `systems/rust.md` |
| **Integrations** (`integrations/`) | Thin adapters mapping core + profiles to specific AI tools | `gemini/`, `claude/`, `codex/` |
| **Antigravity Plugin** (`plugin.json`, `compatibility.json`, `rules/`, `skills/`, `agents/`, `hooks/`) | Native zero-duplication, read-only plugin overlay for Google Antigravity | `rules/AGENTS.md`, 7 `skills/standards-*`, 4 read-only `agents/standards-*`, 2 read-only hooks |
| **Templates** (`templates/`) | Copy-ready starter files for target repositories | `AGENTS.md`, `GEMINI.md`, `CLAUDE.md`, `project-profile.md` |
| **Validation & Diagnostics** (`scripts/`) | Structural repository checks, plugin contract validation, diagnostics CLI, two-tier acceptance suite, and release packaging | `validate_profiles.py`, `validate_plugin.py`, `diagnose_plugin.py`, `test_acceptance.py` |

---

## Explicit Profile Composition

Load `core/` plus **only** the profiles matching your project's verified stack:

### Next.js Application
- [core/ENGINEERING.md](core/ENGINEERING.md)
- [core/PERSONAS.md](core/PERSONAS.md)
- [core/WORKFLOW.md](core/WORKFLOW.md)
- [core/QUALITY-GATES.md](core/QUALITY-GATES.md)
- [profiles/frontend/react.md](profiles/frontend/react.md)
- [profiles/frontend/nextjs.md](profiles/frontend/nextjs.md)

### Django / FastAPI Backend
- [core/ENGINEERING.md](core/ENGINEERING.md)
- [core/PERSONAS.md](core/PERSONAS.md)
- [core/WORKFLOW.md](core/WORKFLOW.md)
- [core/QUALITY-GATES.md](core/QUALITY-GATES.md)
- [profiles/backend/python-backend.md](profiles/backend/python-backend.md)

### Rust + Tauri Desktop Application
- [core/ENGINEERING.md](core/ENGINEERING.md)
- [core/PERSONAS.md](core/PERSONAS.md)
- [core/WORKFLOW.md](core/WORKFLOW.md)
- [core/QUALITY-GATES.md](core/QUALITY-GATES.md)
- [profiles/systems/rust.md](profiles/systems/rust.md)
- [profiles/frontend/react.md](profiles/frontend/react.md)
- [profiles/systems/tauri.md](profiles/systems/tauri.md)

See [docs/profile-selection.md](docs/profile-selection.md) for the full selection guide.

---

## Quick Start

1. **Choose an integration:**
   - **Antigravity Plugin (recommended for Antigravity):**
     ```bash
     agy plugin install https://github.com/Buff-alo/engineering-standards
     ```
   - Gemini CLI / Antigravity manual adapters: [integrations/gemini/README.md](integrations/gemini/README.md)
   - Claude Code: [integrations/claude/README.md](integrations/claude/README.md)
   - Codex / `AGENTS.md`: [integrations/codex/README.md](integrations/codex/README.md)
2. **Pin a version in your project:** Copy the matching starter from [templates/](templates/) and optionally add `project-profile.md` for local overrides. See [docs/customization.md](docs/customization.md).
3. **Validate repository standards:**

```bash
python3 scripts/validate_profiles.py --root . --strict
python3 scripts/check_integrations_and_templates.py --root .
python3 scripts/validate_plugin.py --root . --strict
python3 scripts/diagnose_plugin.py --workspace . --format text
python3 -m unittest discover -s scripts -v
```

For the opt-in Tier 2 live Antigravity CLI acceptance suite (manual/pre-release only):

```bash
python3 scripts/run_live_acceptance.py --plugin-root . --scenarios all --timeout 120
```

> **Note on validation scope:** `validate_profiles.py` checks structural repository consistency (metadata, links, registries, hygiene, and version sync). `check_integrations_and_templates.py` verifies adapter/template completeness and workflow/packaging alignment. `validate_plugin.py` verifies `plugin.json`, `compatibility.json` parity, `rules/AGENTS.md` size and roster parity, skill frontmatter, read-only agent contracts, and read-only hook definitions. `test_acceptance.py` runs Tier 1 deterministic offline tests for all 8 behavioral scenarios; `run_live_acceptance.py` exercises live Antigravity CLI behavior on demand.

---

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Profile Selection & Composition](docs/profile-selection.md)
- [Pinning & Customization](docs/customization.md)
- [Contributing Guidelines](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)
