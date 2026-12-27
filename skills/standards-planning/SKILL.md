---
name: standards-planning
description: >-
  Produces a decision-ready architecture and implementation plan saved to
  docs/plans/<feature-name>.md aligned with core/WORKFLOW.md and
  core/QUALITY-GATES.md. Use before implementing complex, cross-cutting, or
  high-risk features, migrations, or refactors.
---

# Architecture & Implementation Planning

Produce an explicit, risk-proportional plan aligned with [WORKFLOW.md](../../core/WORKFLOW.md) Section 4 and [ENGINEERING.md](../../core/ENGINEERING.md) before editing production code.

## Procedure

1. **Resolve context:** Run `standards-project-detection` to load only the verified stack profiles, `project-profile.md`, and primary persona.
2. **Inspect affected boundaries:** Read existing entry points, schemas, contracts, tests, and CI configuration relevant to the task. Separate verified facts from assumptions.
3. **Clarify blocking ambiguities:** Ask focused questions if requirements, security boundaries, unsupported versions, or irreversible decisions remain unresolved.
4. **Write `docs/plans/<feature-name>.md`** containing:
   - **Context, Goals & Non-Goals** (primary persona and active profiles).
   - **1. System & Security Constraints:** AuthN/AuthZ, rate limits, input validation, concurrency/data integrity, privacy, threat mitigations, and core invariant boundaries.
   - **2. Data & API Contracts:** Exact schemas/types/interfaces matching the project's verified stack.
   - **3. File-by-File Execution Checklist:** Ordered list of files to create/modify with acceptance criteria.
   - **4. Verification Commands:** Exact commands verified from manifests, Makefiles, `project-profile.md`, or CI workflows.
5. **Confirm before implementation:** Summarize key decisions, risks, and open questions with a link to `docs/plans/<feature-name>.md`.

## Rules

- Do not load unrelated stack profiles.
- Never invent APIs, package versions, or verification commands.
