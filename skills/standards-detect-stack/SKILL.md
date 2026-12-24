---
name: standards-detect-stack
description: >-
  Detects a repository's verified technology stack from manifests and lockfiles,
  resolves companion dependencies, and loads only the matching engineering
  standards profiles. Use at task start if SessionStart context is missing, when
  switching subprojects in a monorepo, or when asked to detect/load standards profiles.
---

# Detect Stack & Load Profiles

Follow [WORKFLOW.md](../../core/WORKFLOW.md) Sections 1.1–1.4 and [profile-selection.md](../../docs/profile-selection.md) without duplicating rule text.

## Procedure

1. **Locate the plugin root:** Resolve the directory containing this plugin's `plugin.json` (two levels above this `SKILL.md` file).
2. **Inspect target workspace evidence (targeted, top-level first):**
   - Local instructions: `project-profile.md`, `AGENTS.md`, `GEMINI.md`, `CLAUDE.md`.
   - Manifests & lockfiles: `pyproject.toml`, `uv.lock`, `pom.xml`, `build.gradle`, `build.gradle.kts`, `composer.json`, `composer.lock`, `Cargo.toml`, `Cargo.lock`, `package.json` (and lockfiles), `app.json` / `app.config.*`, `tauri.conf.json` (or `src-tauri/tauri.conf.json`).
   - Infrastructure & CI: `Dockerfile`, `docker-compose*.yml`, `compose*.yml`, `*.tf`, `k8s/`, `.github/workflows/`.
3. **Map verified stack evidence to profiles (including companions):**
   - Python / Django / FastAPI -> `profiles/backend/python-backend.md`
   - Java / Spring Boot -> `profiles/backend/java-springboot.md`
   - PHP / Laravel 12 or 13+ (verify `laravel/framework` constraint in `composer.json`) -> `profiles/backend/php-laravel.md`
   - PHP / Laravel 11 (legacy EOL only) -> `profiles/backend/php-laravel-11.md`
   - React / TypeScript web -> `profiles/frontend/react.md`
   - Next.js -> `profiles/frontend/nextjs.md` **plus** `profiles/frontend/react.md`
   - React Native / Expo -> `profiles/mobile/react-native.md`
   - Rust -> `profiles/systems/rust.md`
   - Tauri -> `profiles/systems/tauri.md` **plus** `profiles/systems/rust.md` and `profiles/frontend/react.md`
   - Docker / Compose / Terraform / K8s / CI/CD -> `profiles/infrastructure/devsecops.md`
   - Substantial LLM / RAG / evals / agent dependencies -> `profiles/ai/ai-llm.md`
4. **Load selectively:**
   - Read `core/ENGINEERING.md`, `core/PERSONAS.md`, `core/WORKFLOW.md`, and `core/QUALITY-GATES.md`.
   - Read **only** the matched `profiles/*.md` files (never load all profiles indiscriminately).
   - Read workspace `project-profile.md` if present and apply the Section 1.4 precedence hierarchy.
5. **Select one primary persona** from `core/PERSONAS.md` based on the dominant discipline of the requested task.

## Output

Report concisely:
- **Verified stack & versions** (citing the exact manifest files inspected).
- **Loaded standards** (`core/*`, matched `profiles/*`, and `project-profile.md` if found).
- **Selected primary persona** (and any specialist perspectives for cross-stack tasks).
- **Discrepancies or missing manifests** (if the repository contradicts the prompt).
