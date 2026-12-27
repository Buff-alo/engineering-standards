#!/usr/bin/env python3
"""Read-only plugin diagnostics aggregator backing standards-diagnostics and CLI."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import re
from typing import Any

from _hook_security import safe_is_file, safe_read_json, safe_read_text
from _stack_detector import detect_stack
from _versioning import detect_versioning

HOOK_SCRIPT_RE = re.compile(r"\./hooks/[A-Za-z0-9_.-]+")
ALLOWED_HOOK_EVENTS = frozenset({"SessionStart", "PreToolUse", "PostToolUse", "PreInvocation", "PostInvocation", "Stop"})
GROUPED_HOOK_EVENTS = frozenset({"PreToolUse", "PostToolUse"})

GATE_SCRIPT_MAP: dict[str, tuple[str, ...]] = {
    "tests": ("test", "tests", "unit", "integration", "e2e"),
    "typecheck": ("typecheck", "type-check", "types", "tsc", "mypy", "pyright"),
    "lint": ("lint", "fmt", "format", "check", "clippy"),
    "build": ("build", "compile", "bundle", "package"),
    "security": ("audit", "security", "bandit", "trivy"),
    "validation": ("validate", "verify"),
}

PROFILE_GATE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "tests": ("pytest", "unittest", "phpunit", "cargo test", "mvn test", "gradle test", "jest", "vitest"),
    "typecheck": ("mypy", "pyright", "tsc", "phpstan", "psalm"),
    "lint": ("ruff", "eslint", "flake8", "clippy", "cargo fmt", "pint"),
    "build": ("next build", "cargo build", "mvn package", "gradle build", "vite build"),
    "security": ("pip-audit", "npm audit", "cargo audit", "composer audit", "bandit", "trivy"),
    "validation": ("validate_profiles.py", "validate_plugin.py", "check_integrations_and_templates.py"),
}


@dataclass(frozen=True)
class HookStatus:
    """Configuration and health summary for one declared hook handler."""

    name: str
    event: str
    enabled: bool
    command: str
    timeout: int | None
    script_exists: bool
    issues: list[str]


@dataclass(frozen=True)
class QualityGateEntry:
    """Discovered quality gate category with verified commands only (never invented)."""

    category: str
    status: str  # "configured" | "not_configured"
    commands: list[str]
    source: str | None


@dataclass(frozen=True)
class DiagnosticsReport:
    """Complete read-only diagnostics payload covering all 10 required fields."""

    plugin_version: str | None
    standards_version: str | None
    version_in_sync: bool
    min_antigravity_version: str | None
    compatibility_issues: list[str]
    detection: dict[str, Any]
    hooks_status: list[HookStatus]
    quality_gates: list[QualityGateEntry]
    versioning_summary: dict[str, Any] | None
    overall_status: str  # "healthy" | "degraded" | "incompatible"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _inspect_hooks(plugin_root: Path) -> list[HookStatus]:
    hooks_data, err = safe_read_json(plugin_root, "hooks.json")
    if err is not None or hooks_data is None:
        return [
            HookStatus(
                name="hooks.json",
                event="config",
                enabled=False,
                command="",
                timeout=None,
                script_exists=False,
                issues=[f"hooks.json unavailable or invalid ({err or 'MISSING'})."],
            )
        ]

    statuses: list[HookStatus] = []
    for hook_name, spec in hooks_data.items():
        if not isinstance(spec, dict):
            statuses.append(
                HookStatus(
                    name=str(hook_name),
                    event="config",
                    enabled=False,
                    command="",
                    timeout=None,
                    script_exists=False,
                    issues=["Hook spec must be a JSON object."],
                )
            )
            continue
        enabled = bool(spec.get("enabled", True))
        for event, entries in spec.items():
            if event == "enabled":
                continue
            if event not in ALLOWED_HOOK_EVENTS or not isinstance(entries, list):
                statuses.append(
                    HookStatus(
                        name=str(hook_name),
                        event=str(event),
                        enabled=enabled,
                        command="",
                        timeout=None,
                        script_exists=False,
                        issues=[f"Invalid or unsupported hook event '{event}'."],
                    )
                )
                continue
            handlers: list[Any] = []
            if event in GROUPED_HOOK_EVENTS:
                for grp in entries:
                    if isinstance(grp, dict) and isinstance(grp.get("hooks"), list):
                        handlers.extend(grp["hooks"])
            else:
                handlers.extend(entries)
            for handler in handlers:
                if not isinstance(handler, dict):
                    continue
                cmd = str(handler.get("command") or "")
                timeout = handler.get("timeout") if isinstance(handler.get("timeout"), int) else None
                issues: list[str] = []
                if timeout is not None and (timeout <= 0 or timeout > 10):
                    issues.append(f"Timeout {timeout}s outside recommended [1, 10]s bound.")
                script_ok = True
                script_matches = HOOK_SCRIPT_RE.findall(cmd)
                if not script_matches:
                    script_ok = False
                    issues.append("No local ./hooks/ script referenced.")
                for match in script_matches:
                    rel = match[2:]
                    if not safe_is_file(plugin_root, rel):
                        script_ok = False
                        issues.append(f"Missing hook script '{rel}'.")
                statuses.append(
                    HookStatus(
                        name=str(hook_name),
                        event=event,
                        enabled=enabled,
                        command=cmd,
                        timeout=timeout,
                        script_exists=script_ok,
                        issues=issues,
                    )
                )
    return statuses


def _discover_quality_gates(workspace: Path) -> list[QualityGateEntry]:
    found: dict[str, tuple[list[str], str]] = {}

    def add_cmd(category: str, command: str, source: str) -> None:
        cmds, src = found.get(category, ([], source))
        if command not in cmds:
            cmds.append(command)
        found[category] = (cmds, src)

    # 1. Verified package.json scripts
    pkg, _ = safe_read_json(workspace, "package.json")
    if isinstance(pkg, dict) and isinstance(pkg.get("scripts"), dict):
        for script_name in sorted(pkg["scripts"].keys()):
            lower = str(script_name).lower()
            for category, tokens in GATE_SCRIPT_MAP.items():
                if any(lower == tok or lower.startswith(tok + ":") or lower.startswith(tok + "-") for tok in tokens):
                    add_cmd(category, f"npm run {script_name}", "package.json")

    # 2. Explicit commands mentioned in project-profile.md
    pp_text, _ = safe_read_text(workspace, "project-profile.md")
    if pp_text:
        for line in pp_text.splitlines():
            stripped = line.strip().strip("`")
            if not stripped:
                continue
            for category, keywords in PROFILE_GATE_KEYWORDS.items():
                if any(kw in stripped for kw in keywords):
                    add_cmd(category, stripped, "project-profile.md")

    # 3. Repository CI/validation scripts when present
    if safe_is_file(workspace, "scripts/validate_profiles.py"):
        add_cmd("validation", "python3 scripts/validate_profiles.py --root . --strict", "scripts/")
    if safe_is_file(workspace, "scripts/validate_plugin.py"):
        add_cmd("validation", "python3 scripts/validate_plugin.py --root . --strict", "scripts/")
    if safe_is_file(workspace, "scripts/check_integrations_and_templates.py"):
        add_cmd("validation", "python3 scripts/check_integrations_and_templates.py --root .", "scripts/")
    if safe_is_file(workspace, "scripts/test_acceptance.py"):
        add_cmd("tests", "python3 -m unittest discover -s scripts -v", "scripts/")

    # 4. Standard Makefile targets
    makefile, _ = safe_read_text(workspace, "Makefile")
    if makefile:
        for line in makefile.splitlines():
            m = re.match(r"^([a-zA-Z0-9_-]+)\s*:", line)
            if not m:
                continue
            target = m.group(1).lower()
            for category, tokens in GATE_SCRIPT_MAP.items():
                if target in tokens:
                    add_cmd(category, f"make {m.group(1)}", "Makefile")

    entries: list[QualityGateEntry] = []
    for category in ("tests", "typecheck", "lint", "build", "security", "validation"):
        if category in found:
            cmds, src = found[category]
            entries.append(QualityGateEntry(category=category, status="configured", commands=cmds, source=src))
        else:
            entries.append(QualityGateEntry(category=category, status="not_configured", commands=[], source=None))
    return entries


def collect_diagnostics(workspace: Path, plugin_root: Path, scan_depth: int = 1) -> DiagnosticsReport:
    """Collect a full read-only diagnostics report for workspace and plugin_root."""
    ws = workspace.resolve()
    pr = plugin_root.resolve()

    compat_issues: list[str] = []
    version_text, v_err = safe_read_text(pr, "VERSION")
    canonical_version = version_text.strip() if (v_err is None and version_text) else None
    if canonical_version is None:
        compat_issues.append(f"VERSION file unavailable ({v_err or 'MISSING'}).")

    plugin_data, p_err = safe_read_json(pr, "plugin.json")
    plugin_version: str | None = None
    if p_err is not None or plugin_data is None:
        compat_issues.append(f"plugin.json unavailable ({p_err or 'MISSING'}).")
    else:
        raw_pv = plugin_data.get("version")
        plugin_version = str(raw_pv) if isinstance(raw_pv, str) else None

    compat_data, c_err = safe_read_json(pr, "compatibility.json")
    standards_version: str | None = None
    min_agy_version: str | None = None
    if c_err is not None or compat_data is None:
        compat_issues.append(f"compatibility.json unavailable ({c_err or 'MISSING'}).")
    else:
        raw_sv = compat_data.get("standardsVersion")
        raw_cpv = compat_data.get("pluginVersion")
        raw_min_agy = compat_data.get("minAntigravityVersion")
        standards_version = str(raw_sv) if isinstance(raw_sv, str) else None
        min_agy_version = str(raw_min_agy) if isinstance(raw_min_agy, str) else None
        if raw_cpv is not None and plugin_version is not None and str(raw_cpv) != plugin_version:
            compat_issues.append(
                f"compatibility.json pluginVersion ({raw_cpv}) differs from plugin.json version ({plugin_version})."
            )

    version_in_sync = (
        canonical_version is not None
        and plugin_version == canonical_version
        and standards_version == canonical_version
        and not any("differs from" in issue for issue in compat_issues)
    )
    if not version_in_sync:
        compat_issues.append(
            f"Version mismatch: VERSION={canonical_version}, plugin.json={plugin_version}, standardsVersion={standards_version}."
        )

    detection = detect_stack(ws, pr, scan_depth=scan_depth)
    hooks_status = _inspect_hooks(pr)
    quality_gates = _discover_quality_gates(ws)

    versioning_summary: dict[str, Any] | None = None
    try:
        v_report = detect_versioning(ws)
        versioning_summary = {
            "status": v_report.status,
            "scheme": v_report.detected_scheme,
            "primary_version": v_report.primary_version,
            "drift_count": len(v_report.drift),
        }
    except Exception:
        versioning_summary = None

    has_hook_issues = any(h.issues for h in hooks_status)
    has_conflicts_error = any(c.severity == "error" for c in detection.conflicts)
    if detection.unsupported_versions or not version_in_sync:
        overall = "incompatible"
    elif (
        compat_issues
        or detection.missing_core
        or detection.missing_profiles
        or has_hook_issues
        or has_conflicts_error
    ):
        overall = "degraded"
    else:
        overall = "healthy"

    return DiagnosticsReport(
        plugin_version=plugin_version,
        standards_version=standards_version,
        version_in_sync=version_in_sync,
        min_antigravity_version=min_agy_version,
        compatibility_issues=compat_issues,
        detection=detection.to_dict(),
        hooks_status=hooks_status,
        quality_gates=quality_gates,
        versioning_summary=versioning_summary,
        overall_status=overall,
    )


def format_diagnostics_text(report: DiagnosticsReport) -> str:
    """Render a concise human-readable diagnostics report."""
    det = report.detection
    lines = [
        "Engineering Standards Diagnostics",
        f"Overall status: {report.overall_status}",
        f"Plugin version: {report.plugin_version or 'unknown'}",
        f"Standards version: {report.standards_version or 'unknown'} (in sync: {'yes' if report.version_in_sync else 'no'})",
        f"Min Antigravity version: {report.min_antigravity_version or 'unspecified'}",
        f"Workspace: {det['workspace']} (scan depth: {det['scan_depth']})",
        f"Primary persona: {det['selected_persona'] or 'none'} ({det['persona_status']})",
    ]
    if report.compatibility_issues:
        lines.append("")
        lines.append("Compatibility issues:")
        for issue in report.compatibility_issues:
            lines.append(f"- {issue}")

    lines.append("")
    lines.append("Core documents:")
    for rel, status in det["core_files"].items():
        lines.append(f"- {rel}: {status}")

    lines.append("")
    lines.append("Selected profiles:")
    if det["selected_profiles"]:
        for prof in det["selected_profiles"]:
            lines.append(f"- {prof}")
    else:
        lines.append("- none")

    if det["missing_profiles"]:
        lines.append("")
        lines.append("Missing profiles:")
        for prof in det["missing_profiles"]:
            lines.append(f"- {prof}")

    if det["companion_resolution"]:
        lines.append("")
        lines.append("Companion profile resolution:")
        for comp, owners in det["companion_resolution"].items():
            lines.append(f"- {comp} <- required by {', '.join(owners)}")

    if det["evidence"]:
        lines.append("")
        lines.append("Detected stack evidence:")
        for ev in det["evidence"]:
            ver = f" ({ev['version_raw']})" if ev["version_raw"] else ""
            lines.append(f"- {ev['framework']}{ver} via {ev['manifest']} -> {ev['profile'] or 'none'}")

    if det["ambiguities"]:
        lines.append("")
        lines.append("Ambiguities:")
        for amb in det["ambiguities"]:
            lines.append(f"- [{amb['code']}] {amb['message']}")

    if det["unsupported_versions"]:
        lines.append("")
        lines.append("Unsupported versions:")
        for inc in det["unsupported_versions"]:
            lines.append(f"- {inc['message']}")

    if det["conflicts"]:
        lines.append("")
        lines.append("Conflicts:")
        for conf in det["conflicts"]:
            lines.append(f"- [{conf['severity'].upper()}] {conf['code']}: {conf['message']} ({conf['resolution']})")

    lines.append("")
    lines.append("Hooks status:")
    for hook in report.hooks_status:
        state = "enabled" if hook.enabled else "disabled"
        ok = "ok" if (hook.script_exists and not hook.issues) else f"issues: {'; '.join(hook.issues)}"
        lines.append(f"- {hook.name} ({hook.event}, {state}, timeout={hook.timeout}s): {ok}")

    lines.append("")
    lines.append("Applicable quality gates:")
    for gate in report.quality_gates:
        if gate.status == "configured":
            lines.append(f"- {gate.category}: {', '.join(gate.commands)} (source: {gate.source})")
        else:
            lines.append(f"- {gate.category}: not configured")

    return "\n".join(lines)


def format_detection_text(detection: dict[str, Any]) -> str:
    """Render a concise stack detection summary (--mode detect)."""
    lines = [
        f"Stack Detection: {detection['workspace']} (scan depth: {detection['scan_depth']})",
        f"Primary persona: {detection['selected_persona'] or 'none'} ({detection['persona_status']})",
        f"Selected profiles: {', '.join(detection['selected_profiles']) if detection['selected_profiles'] else 'none'}",
    ]
    if detection["companion_resolution"]:
        lines.append("Companions:")
        for comp, owners in detection["companion_resolution"].items():
            lines.append(f"- {comp} <- {', '.join(owners)}")
    if detection["missing_profiles"]:
        lines.append(f"Missing profiles: {', '.join(detection['missing_profiles'])}")
    if detection["ambiguities"]:
        lines.append("Ambiguities:")
        for amb in detection["ambiguities"]:
            lines.append(f"- {amb['message']}")
    if detection["unsupported_versions"]:
        lines.append("Unsupported versions:")
        for inc in detection["unsupported_versions"]:
            lines.append(f"- {inc['message']}")
    if detection["conflicts"]:
        lines.append("Conflicts:")
        for conf in detection["conflicts"]:
            lines.append(f"- [{conf['severity'].upper()}] {conf['code']}: {conf['message']}")
    return "\n".join(lines)
