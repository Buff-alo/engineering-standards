---
name: standards-architecture-plan
description: >-
  Produces a structured, decision-ready architecture and implementation plan
  saved to docs/plans/<feature-name>.md containing system/security constraints,
  exact data and API contracts, a file-by-file execution checklist, and
  verification commands. Use before implementing complex or cross-cutting features.
---

# Architecture & Implementation Planning

Follow [WORKFLOW.md](../../core/WORKFLOW.md), [ENGINEERING.md](../../core/ENGINEERING.md), and [QUALITY-GATES.md](../../core/QUALITY-GATES.md) to produce an explicit plan before editing production code.

## Procedure

1. **Load context:** Ensure the repository's verified stack, `project-profile.md`, matched `profiles/*.md`, and primary persona from `core/PERSONAS.md` are loaded via `standards-detect-stack`.
2. **Inspect affected boundaries:** Read existing entry points, schemas, contracts, tests, and CI config relevant to the feature. Separate confirmed facts from assumptions.
3. **Clarify blocking ambiguities:** Ask concise questions if requirements, security boundaries, or irreversible decisions are genuinely underspecified.
4. **Write `docs/plans/<feature-name>.md`** containing:
   - **Context, Goals & Non-Goals** (including primary persona and active profiles).
   - **1. System & Security Constraints:** AuthN/AuthZ, rate limits, input validation, concurrency/data integrity, privacy, threat mitigations, and core invariant boundaries.
   - **2. Data & API Contracts:** Exact schemas/interfaces matching the project's language (SQL DDL, Protobuf, Rust structs, Go interfaces, TypeScript types, JSON schemas, or CLI contracts).
   - **3. File-by-File Execution Checklist:** Ordered list of files to create or modify, each with explicit acceptance criteria.
   - **4. Verification Commands:** Exact test, type-check, lint, build, and migration/validation commands verified from the repository.
5. **Confirm before implementation:** Present a brief summary with a link to `docs/plans/<feature-name>.md`, highlighting open decisions or risks. Do not silently jump into broad code edits without alignment.

## Rules

- Keep plans proportional to risk and favor the smallest coherent design (avoid speculative abstractions).
- Never invent APIs, package versions, or commands not confirmed in repository manifests or official docs.
