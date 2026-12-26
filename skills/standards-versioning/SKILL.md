---
name: standards-versioning
description: >-
  Discovers an application's versioning scheme, sources of truth, git tags,
  CHANGELOG, and release automation, reports drift across version files,
  recommends a versioning strategy when missing or partial, and optionally
  scaffolds missing versioning/release files with user confirmation. Use when
  checking, aligning, recommending, or setting up application versioning.
---

# Application Versioning Discovery & Recommendation

Inspect repository evidence directly before recommending or modifying any version file. Follow the non-negotiable invariants in [ENGINEERING.md](../../core/ENGINEERING.md) and [WORKFLOW.md](../../core/WORKFLOW.md).

## Procedure

1. **Run automated discovery (read-only first):**
   Resolve the plugin root (two levels above this `SKILL.md`) and run:
   ```bash
   python3 <plugin-root>/scripts/detect_versioning.py --root . --format json
   ```
   (Use `--format text` if a concise terminal summary is preferred.)
2. **Summarize what was discovered:**
   - **Status:** `configured`, `partial`, `drift`, or `unversioned`.
   - **Detected scheme & primary version:** e.g., `semver`, `calver`, `pep440`, or `custom`, citing each authoritative manifest (`VERSION`, `package.json`, `pyproject.toml`, `Cargo.toml`, `composer.json`, `pom.xml`, `build.gradle*`, `plugin.json`, `tauri.conf.json`, `app.json`).
   - **Informational sources:** `CHANGELOG.md` latest entry and latest git tag.
   - **Automation:** Detected release tools (`release-please`, `changesets`, `semantic-release`, `bump_version.py`, `goreleaser`, `python-semantic-release`, `commitizen`, `gh-release`, etc.) and whether recent commits follow Conventional Commits.
3. **Report drift & inconsistencies:**
   - Highlight every `VERSION_MISMATCH` (error), `SCHEME_MISMATCH` / `CHANGELOG_MISMATCH` (warning), or `TAG_BEHIND_OR_AHEAD` (info).
   - Never silently overwrite or bump a version file to hide a mismatch; confirm which value is the authoritative source of truth first.
4. **Recommend a strategy when missing or partial:**
   - Libraries, CLIs, plugins, Cargo crates, publishable npm/PyPI packages: **SemVer** (`MAJOR.MINOR.PATCH`).
   - Continuously deployed private web/service applications: **CalVer** (`YYYY.MM.PATCH`) or **SemVer** with release tags.
   - Commit-driven automation: **Conventional Commits** (`feat:`, `fix:`, `feat!:` / `BREAKING CHANGE:`) paired with ecosystem-native tooling (`release-please`, `changesets`, `semantic-release`, `python-semantic-release`, or a zero-dependency `scripts/bump_version.py` + GitHub Actions release workflow).
5. **Offer scaffolding (only with user confirmation):**
   - For missing items listed in `recommendation.scaffold_candidates`, propose creating the minimal set needed:
     - `VERSION` (single-line canonical version file when no manifest holds the version)
     - `CHANGELOG.md` (Keep a Changelog format starting at the baseline version or `Unreleased`)
     - `scripts/bump_version.py` (Conventional Commits bump + sync script)
     - `.github/workflows/release.yml` (least-privilege `permissions`, SHA-pinned actions, `env:`-bound outputs, tag + GitHub Release)
   - Never commit secrets, create git tags, or push releases without explicit authorization.

## Output

Report concisely:
- **Current state:** Status, scheme, primary version, authoritative sources, latest tag, and detected automation.
- **Drift:** Any mismatches found (with affected paths).
- **Recommendation:** Suggested scheme, rationale, and automation path.
- **Optional next step:** Exact files that can be scaffolded or aligned once the user confirms.
