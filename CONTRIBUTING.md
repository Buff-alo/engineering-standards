# Contributing to engineering-standards

Contributions that improve clarity, correctness, security rigor, and cross-tool consistency are welcome.

---

## Design Principles for Changes

1. **Keep `core/` universal and tool-agnostic.** Framework-specific dependencies, patterns, and CLI commands belong in `profiles/`, never in `core/`.
2. **Keep `integrations/` thin.** Tool adapters (`GEMINI.md`, `CLAUDE.md`, `AGENTS.md`) must point to `core/` and `profiles/` rather than duplicating rules.
3. **Avoid machine-local assumptions.** Never commit personal filesystem paths, internal secrets, or unconfigurable local hostnames inside `core/` or `profiles/`.
4. **Preserve explicit precedence and core invariants.** Project-specific contracts may specialize tooling, versions, and architecture, but MUST NOT silently weaken security, privacy, data integrity, or honest verification invariants. Safety and security constraints override everything.

---

## Adding or Updating a Stack Profile

Every profile under `profiles/<domain>/<name>.md` MUST:

1. Include the standard metadata header:
   - `**ID:** \`<domain>/<name>\``
   - `**Persona:** <Exact persona name from core/PERSONAS.md>`
   - `**Scope:** <Technologies and responsibilities>`
   - `**When to use:** <Clear trigger conditions>`
   - `**Companion profiles:** \`<domain>/<other>.md\` (or \`None\`)`
2. Include the `## Profile Contract` section referencing `core/`.
3. Register the new profile in:
   - [core/QUALITY-GATES.md](core/QUALITY-GATES.md) (Canonical profile registry)
   - [core/WORKFLOW.md](core/WORKFLOW.md) (Profile mapping table)
   - [docs/profile-selection.md](docs/profile-selection.md) (Selection matrix, if applicable)
4. If the profile introduces a new discipline, add its primary persona to [core/PERSONAS.md](core/PERSONAS.md).

---

## Required Verification Before Opening a PR

Run the structural consistency validator, integration/template checks, packaging syntax check, and unit tests, ensuring zero errors or strict-mode warnings:

```bash
python3 scripts/validate_profiles.py --root . --strict
python3 scripts/check_integrations_and_templates.py --root .
python3 -m unittest discover -s scripts -v
bash -n scripts/package_release.sh
```

Document any breaking or behavioral changes under `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md) following Semantic Versioning.

---

## Automated Versioning and Releases

This repository uses `master` as its default integration branch and [Conventional Commits](https://www.conventionalcommits.org/) with direct auto-bumping in [.github/workflows/release.yml](.github/workflows/release.yml) via [scripts/bump_version.py](scripts/bump_version.py):

- `fix: ...`, `perf: ...`, `revert: ...` → Patch bump (`1.0.x`)
- `feat: ...` → Minor bump (`1.x.0`)
- `feat!: ...` or `BREAKING CHANGE:` footer → Major bump (`x.0.0`)
- Other commit types (`chore:`, `docs:`, `ci:`, `test:`, `refactor:`) → No version bump

Pushing qualifying commits to `master` automatically updates `VERSION`, `.release-please-manifest.json`, `plugin.json`, `core/*.md` version headers, and `CHANGELOG.md`, commits `chore(release): vX.Y.Z [skip ci]`, creates the `vX.Y.Z` annotated tag, pushes both, publishes the GitHub Release, and attaches `.tar.gz`, `.zip`, and `SHA256SUMS.txt` assets.

You can also trigger a release manually via `workflow_dispatch` in GitHub Actions (with `bump` set to `auto`, `patch`, `minor`, or `major`), or preview a bump locally with:

```bash
python3 scripts/bump_version.py --root . --bump auto --dry-run
```

> **Note on branch protection:** Because the workflow pushes the release commit and tag directly to `master` using `GITHUB_TOKEN`, if `master` restricts direct pushes, allow the workflow actor or switch to a scoped GitHub App token.
