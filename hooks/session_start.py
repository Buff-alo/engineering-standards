#!/usr/bin/env python3
"""SessionStart hook: read-only, deterministic stack detection and standards path injection."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys

from _hook_security import (
    emit_stderr_diagnostic,
    is_recursive_invocation,
    read_bounded_stdin,
    sanitize_diagnostic,
)
from _stack_detector import DetectionReport, detect_stack
from _versioning import detect_versioning, format_session_summary

HOOK_NAME = "standards-session-detect"


def _emit_system_message(message: str) -> None:
    print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": message}}]}))


def _emit_degraded(code: str, summary: str) -> None:
    safe_summary = sanitize_diagnostic(summary, 240)
    emit_stderr_diagnostic(HOOK_NAME, "WARN", code, safe_summary)
    _emit_system_message(
        f"Engineering Standards SessionStart hook degraded ({code}): {safe_summary}. "
        "Do not assume standards or checks were verified; run standards-diagnostics."
    )


def resolve_workspace(payload: dict) -> Path | None:
    """Extract the workspace directory from SessionStart stdin payload."""
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        candidate = Path(cwd)
        if candidate.is_dir():
            return candidate
    workspaces = payload.get("workspacePaths")
    if isinstance(workspaces, list):
        for item in workspaces:
            if isinstance(item, str) and item.strip():
                candidate = Path(item)
                if candidate.is_dir():
                    return candidate
    return None


def resolve_plugin_root() -> tuple[Path, str | None]:
    """Resolve plugin root via PLUGIN_ROOT env var or script parent directory."""
    env_root = os.environ.get("PLUGIN_ROOT")
    if env_root:
        candidate = Path(env_root)
        if candidate.is_dir():
            return candidate.resolve(), None
        return Path(__file__).resolve().parent.parent, "INVALID_PLUGIN_ROOT"
    return Path(__file__).resolve().parent.parent, None


def build_message(
    report: DetectionReport,
    workspace: Path,
    plugin_root: Path,
    degradations: list[str],
) -> str:
    """Format a concise SessionStart message pointing to canonical files and findings."""
    lines = [
        "Engineering Standards plugin active (read-only SessionStart). Read these canonical files before substantive design, implementation, or review work:",
        "",
        "Core standards:",
    ]
    for rel, status in report.core_files.items():
        if status == "present":
            lines.append(f"- {plugin_root / rel}")
        else:
            lines.append(f"- MISSING: {rel}")

    if report.selected_persona:
        lines.append("")
        lines.append(f"Primary persona: {report.selected_persona} ({report.persona_status})")
    elif report.persona_status == "ambiguous":
        lines.append("")
        lines.append("Primary persona: ambiguous (multiple domains detected; select based on task).")

    lines.append("")
    if report.selected_profiles:
        lines.append("Detected stack profiles (including companions):")
        for rel in report.selected_profiles:
            if rel in report.missing_profiles:
                lines.append(f"- MISSING: {rel} (do not fabricate standards)")
            else:
                lines.append(f"- {plugin_root / rel}")
    else:
        lines.append(
            "No stack profiles auto-detected at workspace root. Run standards-project-detection for subdirectories, monorepos, or ambiguous stacks."
        )

    if report.missing_profiles:
        missing_unlisted = [p for p in report.missing_profiles if p not in report.selected_profiles]
        if missing_unlisted:
            lines.append("")
            lines.append("Missing referenced profiles (do not fabricate):")
            for rel in missing_unlisted:
                lines.append(f"- {rel}")

    if report.companion_resolution:
        lines.append("")
        lines.append("Companion resolution:")
        for comp, owners in report.companion_resolution.items():
            lines.append(f"- {comp} <- required by {', '.join(owners)}")

    if report.ambiguities:
        lines.append("")
        lines.append("Ambiguous manifests (no framework profile guessed):")
        for amb in report.ambiguities:
            lines.append(f"- [{amb.code}] {amb.manifest}")

    if report.unsupported_versions:
        lines.append("")
        lines.append("Unsupported framework versions detected:")
        for inc in report.unsupported_versions:
            lines.append(f"- {inc.framework} {inc.detected_version} (supported: {inc.supported_range})")

    if report.conflicts:
        lines.append("")
        lines.append("Conflicts detected (apply core/WORKFLOW.md Section 1.4 precedence):")
        for conf in report.conflicts:
            lines.append(f"- [{conf.severity.upper()}] {conf.code}: {conf.message}")

    if report.project_profile_path:
        lines.append("")
        lines.append(f"Workspace project contract detected: {report.project_profile_path}")
        lines.append("Apply core/WORKFLOW.md Section 1.4 precedence and override boundaries.")

    if report.warnings:
        lines.append("")
        lines.append("Warnings:")
        for warn in report.warnings[:5]:
            lines.append(f"- {sanitize_diagnostic(warn, 180)}")

    if (workspace / ".git").exists() and shutil.which("git") is None:
        degradations.append("git binary unavailable; versioning metadata skipped")
        emit_stderr_diagnostic(HOOK_NAME, "WARN", "MISSING_DEPENDENCY", "git binary not found in PATH.")
    else:
        try:
            version_report = detect_versioning(workspace)
            lines.append("")
            lines.append(format_session_summary(version_report))
        except Exception:
            degradations.append("versioning inspection failed")
            emit_stderr_diagnostic(HOOK_NAME, "WARN", "VERSIONING_ERROR", "detect_versioning failed.")

    if degradations:
        lines.append("")
        lines.append(
            "Degraded checks: "
            + "; ".join(degradations)
            + ". Run standards-diagnostics for details; do not assume checks passed."
        )

    return "\n".join(lines)


def main() -> int:
    if is_recursive_invocation():
        emit_stderr_diagnostic(HOOK_NAME, "INFO", "RECURSION_GUARD", "Skipped recursive hook invocation.")
        print("{}")
        return 0

    try:
        raw, stdin_err = read_bounded_stdin()
        if stdin_err is not None or raw is None:
            _emit_degraded(stdin_err or "STDIN_ERROR", "Could not read hook stdin payload.")
            return 0

        if raw.strip():
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                _emit_degraded("INVALID_JSON", "Malformed JSON received on SessionStart stdin.")
                return 0
        else:
            payload = {}

        if not isinstance(payload, dict):
            _emit_degraded("INVALID_PAYLOAD_TYPE", "SessionStart stdin payload must be a JSON object.")
            return 0

        workspace = resolve_workspace(payload)
        if workspace is None:
            _emit_degraded("MISSING_WORKSPACE", "No valid workspace directory provided in SessionStart payload.")
            return 0

        plugin_root, root_err = resolve_plugin_root()
        degradations: list[str] = []
        if root_err is not None:
            degradations.append("PLUGIN_ROOT invalid; fell back to script parent directory")
            emit_stderr_diagnostic(HOOK_NAME, "WARN", root_err, "PLUGIN_ROOT did not point to an existing directory.")

        report = detect_stack(workspace, plugin_root, scan_depth=0)
        if report.missing_core:
            degradations.append(f"missing core file(s): {', '.join(report.missing_core)}")
            emit_stderr_diagnostic(HOOK_NAME, "WARN", "MISSING_CORE_FILE", f"Missing {len(report.missing_core)} core file(s).")
        if report.missing_profiles:
            degradations.append(f"missing profile file(s): {', '.join(report.missing_profiles)}")
            emit_stderr_diagnostic(HOOK_NAME, "WARN", "MISSING_PROFILE_FILE", f"Missing {len(report.missing_profiles)} profile file(s).")

        message = build_message(report, workspace, plugin_root, degradations)
        _emit_system_message(message)
        return 0
    except Exception:
        _emit_degraded("INTERNAL_ERROR", "Unexpected internal error during SessionStart detection.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
