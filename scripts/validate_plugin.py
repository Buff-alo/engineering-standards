#!/usr/bin/env python3
"""Validate Antigravity plugin manifest, rules budget, skills, agents, and hooks."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ALLOWED_PLUGIN_FIELDS = frozenset(
    {
        "name",
        "displayName",
        "version",
        "description",
        "logo",
        "suggestedPrompts",
        "author",
        "homepage",
        "repository",
        "disabled",
    }
)
ALLOWED_LOGO_EXTENSIONS = frozenset({".png", ".svg", ".jpg", ".jpeg", ".webp"})
ALLOWED_HOOK_EVENTS = frozenset(
    {"SessionStart", "PreToolUse", "PostToolUse", "PreInvocation", "PostInvocation", "Stop"}
)
GROUPED_HOOK_EVENTS = frozenset({"PreToolUse", "PostToolUse"})
CORE_FILES = (
    "core/ENGINEERING.md",
    "core/PERSONAS.md",
    "core/WORKFLOW.md",
    "core/QUALITY-GATES.md",
)
EXPECTED_PLUGIN_NAME = "engineering-standards"
REQUIRED_PREFIX = "standards-"
MAX_RULE_BYTES = 4096
HARD_RULE_LIMIT_BYTES = 24000

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
LINK_RE = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
BACKTICK_PATH_RE = re.compile(r"`((?:core|profiles)/[A-Za-z0-9_./-]+\.md)`")
QUOTED_NORM_PATH_RE = re.compile(r"""["']((?:core|profiles)/[A-Za-z0-9_./-]+\.md)["']""")
HOOK_SCRIPT_RE = re.compile(r"\./hooks/[A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class PluginFinding:
    """Single plugin validation finding."""

    severity: str
    code: str
    path: Path
    message: str

    def format(self) -> str:
        return f"[{self.severity}] {self.code} {self.path} - {self.message}"


def parse_frontmatter(text: str) -> dict[str, str] | None:
    """Parse minimal YAML frontmatter (supports scalar and folded `>-` / `>` values)."""
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end == -1:
        return None
    raw_block = text[4:end]
    result: dict[str, str] = {}
    current_key: str | None = None
    multiline_parts: list[str] = []

    def flush() -> None:
        nonlocal current_key, multiline_parts
        if current_key is not None:
            result[current_key] = " ".join(part.strip() for part in multiline_parts if part.strip())
            current_key = None
            multiline_parts = []

    for line in raw_block.splitlines():
        if not line.strip():
            continue
        if line[0] in (" ", "\t") and current_key is not None:
            multiline_parts.append(line.strip())
            continue
        flush()
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val in (">", ">-", "|", "|-"):
            current_key = key
            multiline_parts = []
        else:
            result[key] = val.strip('"').strip("'")
    flush()
    return result


def check_plugin_json(root: Path, findings: list[PluginFinding]) -> None:
    rel = Path("plugin.json")
    path = root / rel
    if not path.is_file():
        findings.append(PluginFinding("ERROR", "MISSING_PLUGIN_JSON", rel, "plugin.json is missing."))
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        findings.append(PluginFinding("ERROR", "INVALID_PLUGIN_JSON", rel, f"Invalid JSON: {exc}"))
        return
    if not isinstance(data, dict):
        findings.append(PluginFinding("ERROR", "INVALID_PLUGIN_JSON", rel, "plugin.json root must be an object."))
        return

    unknown = sorted(set(data.keys()) - ALLOWED_PLUGIN_FIELDS)
    if unknown:
        findings.append(
            PluginFinding(
                "ERROR",
                "UNKNOWN_PLUGIN_FIELD",
                rel,
                f"Unsupported top-level field(s): {', '.join(unknown)}.",
            )
        )

    name = data.get("name")
    if name != EXPECTED_PLUGIN_NAME:
        findings.append(
            PluginFinding("ERROR", "INVALID_PLUGIN_NAME", rel, f"Expected name '{EXPECTED_PLUGIN_NAME}', got {name!r}.")
        )

    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        findings.append(PluginFinding("ERROR", "MISSING_DESCRIPTION", rel, "description must be a non-empty string."))

    version = data.get("version")
    if not isinstance(version, str) or not SEMVER_RE.match(version):
        findings.append(PluginFinding("ERROR", "INVALID_VERSION", rel, f"Invalid SemVer version: {version!r}."))
    else:
        version_file = root / "VERSION"
        if version_file.is_file():
            repo_version = version_file.read_text(encoding="utf-8").strip()
            if version != repo_version:
                findings.append(
                    PluginFinding(
                        "ERROR",
                        "VERSION_MISMATCH",
                        rel,
                        f"plugin.json version '{version}' does not match VERSION '{repo_version}'.",
                    )
                )

    logo = data.get("logo")
    if logo is not None:
        if not isinstance(logo, str) or not logo.strip():
            findings.append(PluginFinding("ERROR", "INVALID_LOGO", rel, "logo must be a non-empty relative path."))
        elif logo.startswith(("/", "http://", "https://")) or Path(logo).suffix.lower() not in ALLOWED_LOGO_EXTENSIONS:
            findings.append(
                PluginFinding("ERROR", "INVALID_LOGO", rel, f"logo '{logo}' must be a relative image path.")
            )
        else:
            logo_path = (root / logo).resolve()
            if not logo_path.is_relative_to(root.resolve()) or not logo_path.is_file():
                findings.append(PluginFinding("ERROR", "MISSING_LOGO", rel, f"logo file '{logo}' does not exist."))

    prompts = data.get("suggestedPrompts")
    if prompts is not None:
        if (
            not isinstance(prompts, list)
            or not (1 <= len(prompts) <= 3)
            or any(not isinstance(p, str) or not p.strip() for p in prompts)
        ):
            findings.append(
                PluginFinding(
                    "ERROR",
                    "INVALID_SUGGESTED_PROMPTS",
                    rel,
                    "suggestedPrompts must contain 1 to 3 non-empty strings.",
                )
            )


def check_rules(root: Path, findings: list[PluginFinding]) -> None:
    rel = Path("rules/AGENTS.md")
    path = root / rel
    if not path.is_file():
        findings.append(PluginFinding("ERROR", "MISSING_RULES_ANCHOR", rel, "rules/AGENTS.md is missing."))
        return
    raw = path.read_bytes()
    size = len(raw)
    if size > HARD_RULE_LIMIT_BYTES:
        findings.append(
            PluginFinding(
                "ERROR",
                "RULE_EXCEEDS_HARD_LIMIT",
                rel,
                f"rules/AGENTS.md is {size} bytes (Antigravity cap is {HARD_RULE_LIMIT_BYTES}).",
            )
        )
    elif size > MAX_RULE_BYTES:
        findings.append(
            PluginFinding(
                "ERROR",
                "RULE_EXCEEDS_TARGET_BUDGET",
                rel,
                f"rules/AGENTS.md is {size} bytes (target cap is {MAX_RULE_BYTES}).",
            )
        )
    text = raw.decode("utf-8")
    if text.startswith("---\n"):
        findings.append(
            PluginFinding("ERROR", "RULE_HAS_FRONTMATTER", rel, "rules/AGENTS.md must not include YAML frontmatter.")
        )
    for core_ref in CORE_FILES:
        if core_ref not in text:
            findings.append(PluginFinding("ERROR", "RULE_MISSING_CORE_REF", rel, f"Missing reference to '{core_ref}'."))


def check_references(root: Path, rel: Path, text: str, findings: list[PluginFinding]) -> None:
    resolved_root = root.resolve()
    file_path = root / rel
    for match in LINK_RE.finditer(text):
        target = match.group(1)
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target_str = target.split("#", 1)[0]
        if not target_str:
            continue
        candidate = (file_path.parent / target_str).resolve()
        if not candidate.is_relative_to(resolved_root) or not candidate.exists():
            findings.append(PluginFinding("ERROR", "BROKEN_LINK", rel, f"Broken relative link '{target}'."))
    for match in BACKTICK_PATH_RE.finditer(text):
        quoted = match.group(1)
        if "<" in quoted or "*" in quoted:
            continue
        candidate = (root / quoted).resolve()
        if not candidate.is_relative_to(resolved_root) or not candidate.exists():
            findings.append(PluginFinding("ERROR", "BROKEN_REFERENCE", rel, f"Referenced path '{quoted}' not found."))


def check_skills(root: Path, findings: list[PluginFinding]) -> None:
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        findings.append(PluginFinding("ERROR", "MISSING_SKILLS_DIR", Path("skills"), "skills/ directory is missing."))
        return
    skill_dirs = sorted(p for p in skills_dir.iterdir() if p.is_dir())
    if not skill_dirs:
        findings.append(PluginFinding("ERROR", "NO_SKILLS_FOUND", Path("skills"), "No skills found under skills/."))
        return
    for sdir in skill_dirs:
        rel = Path("skills") / sdir.name / "SKILL.md"
        skill_md = root / rel
        if not skill_md.is_file():
            findings.append(PluginFinding("ERROR", "MISSING_SKILL_MD", rel, "Missing SKILL.md."))
            continue
        text = skill_md.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        if fm is None:
            findings.append(PluginFinding("ERROR", "MISSING_FRONTMATTER", rel, "SKILL.md requires YAML frontmatter."))
            continue
        name = fm.get("name", "")
        desc = fm.get("description", "")
        if not name.startswith(REQUIRED_PREFIX) or name != sdir.name:
            findings.append(
                PluginFinding(
                    "ERROR",
                    "INVALID_SKILL_NAME",
                    rel,
                    f"Skill name '{name}' must match directory '{sdir.name}' and start with '{REQUIRED_PREFIX}'.",
                )
            )
        if not desc:
            findings.append(PluginFinding("ERROR", "MISSING_SKILL_DESCRIPTION", rel, "Skill description is required."))
        check_references(root, rel, text, findings)


def check_agents(root: Path, findings: list[PluginFinding]) -> None:
    agents_dir = root / "agents"
    if not agents_dir.is_dir():
        findings.append(PluginFinding("ERROR", "MISSING_AGENTS_DIR", Path("agents"), "agents/ directory is missing."))
        return
    agent_files = sorted(agents_dir.glob("*.md"))
    if not agent_files:
        findings.append(PluginFinding("ERROR", "NO_AGENTS_FOUND", Path("agents"), "No agent files found under agents/."))
        return
    for afile in agent_files:
        rel = Path("agents") / afile.name
        text = afile.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        if fm is None:
            findings.append(PluginFinding("ERROR", "MISSING_FRONTMATTER", rel, "Agent file requires YAML frontmatter."))
            continue
        name = fm.get("name", "")
        desc = fm.get("description", "")
        tools = fm.get("tools", "")
        if not name.startswith(REQUIRED_PREFIX) or name != afile.stem:
            findings.append(
                PluginFinding(
                    "ERROR",
                    "INVALID_AGENT_NAME",
                    rel,
                    f"Agent name '{name}' must match file stem '{afile.stem}' and start with '{REQUIRED_PREFIX}'.",
                )
            )
        if not desc:
            findings.append(PluginFinding("ERROR", "MISSING_AGENT_DESCRIPTION", rel, "Agent description is required."))
        if not tools:
            findings.append(PluginFinding("ERROR", "MISSING_AGENT_TOOLS", rel, "Agent tools field is required."))
        check_references(root, rel, text, findings)


def validate_handler(rel: Path, handler: object, root: Path, findings: list[PluginFinding]) -> None:
    if not isinstance(handler, dict):
        findings.append(PluginFinding("ERROR", "INVALID_HOOK_HANDLER", rel, "Hook handler must be an object."))
        return
    htype = handler.get("type", "command")
    if htype != "command":
        findings.append(PluginFinding("ERROR", "UNSUPPORTED_HOOK_TYPE", rel, f"Unsupported hook type {htype!r}."))
    cmd = handler.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        findings.append(PluginFinding("ERROR", "MISSING_HOOK_COMMAND", rel, "Hook handler requires non-empty command."))
        return
    timeout = handler.get("timeout")
    if timeout is not None and (not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0):
        findings.append(PluginFinding("ERROR", "INVALID_HOOK_TIMEOUT", rel, f"Invalid timeout {timeout!r}."))
    for match in HOOK_SCRIPT_RE.finditer(cmd):
        script_rel = match.group(0)[2:]
        script_path = (root / script_rel).resolve()
        if not script_path.is_relative_to(root.resolve()) or not script_path.is_file():
            findings.append(
                PluginFinding("ERROR", "MISSING_HOOK_SCRIPT", rel, f"Hook script '{script_rel}' does not exist.")
            )


def check_hooks(root: Path, findings: list[PluginFinding]) -> None:
    rel = Path("hooks.json")
    path = root / rel
    if not path.is_file():
        findings.append(PluginFinding("ERROR", "MISSING_HOOKS_JSON", rel, "hooks.json is missing at plugin root."))
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        findings.append(PluginFinding("ERROR", "INVALID_HOOKS_JSON", rel, f"Invalid JSON: {exc}"))
        return
    if not isinstance(data, dict) or not data:
        findings.append(PluginFinding("ERROR", "INVALID_HOOKS_JSON", rel, "hooks.json must be a non-empty object."))
        return

    for hook_name, spec in data.items():
        if not isinstance(spec, dict):
            findings.append(PluginFinding("ERROR", "INVALID_HOOK_SPEC", rel, f"Hook '{hook_name}' must be an object."))
            continue
        for key, value in spec.items():
            if key == "enabled":
                if not isinstance(value, bool):
                    findings.append(
                        PluginFinding("ERROR", "INVALID_HOOK_ENABLED", rel, f"Hook '{hook_name}.enabled' must be bool.")
                    )
                continue
            if key not in ALLOWED_HOOK_EVENTS:
                findings.append(
                    PluginFinding("ERROR", "UNKNOWN_HOOK_EVENT", rel, f"Hook '{hook_name}' uses unknown event '{key}'.")
                )
                continue
            if not isinstance(value, list):
                findings.append(
                    PluginFinding("ERROR", "INVALID_HOOK_EVENT_LIST", rel, f"'{hook_name}.{key}' must be a list.")
                )
                continue
            if key in GROUPED_HOOK_EVENTS:
                for group in value:
                    if not isinstance(group, dict) or not isinstance(group.get("matcher"), str) or not isinstance(group.get("hooks"), list):
                        findings.append(
                            PluginFinding(
                                "ERROR",
                                "INVALID_HOOK_GROUP",
                                rel,
                                f"'{hook_name}.{key}' entries must have string 'matcher' and list 'hooks'.",
                            )
                        )
                        continue
                    for handler in group["hooks"]:
                        validate_handler(rel, handler, root, findings)
            else:
                for handler in value:
                    validate_handler(rel, handler, root, findings)

    session_script = root / "hooks/session_start.py"
    if session_script.is_file():
        text = session_script.read_text(encoding="utf-8")
        for match in QUOTED_NORM_PATH_RE.finditer(text):
            ref = match.group(1)
            target = (root / ref).resolve()
            if not target.is_relative_to(root.resolve()) or not target.is_file():
                findings.append(
                    PluginFinding(
                        "ERROR",
                        "BROKEN_HOOK_REFERENCE",
                        Path("hooks/session_start.py"),
                        f"Referenced path '{ref}' does not exist.",
                    )
                )


def run_validation(root: Path) -> list[PluginFinding]:
    findings: list[PluginFinding] = []
    check_plugin_json(root, findings)
    check_rules(root, findings)
    check_skills(root, findings)
    check_agents(root, findings)
    check_hooks(root, findings)
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Antigravity plugin layout and contracts.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Path to engineering-standards repository root (default: .)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as errors.",
    )
    args = parser.parse_args(argv)

    if not args.root.is_dir():
        print(f"Error: root path '{args.root}' is not an existing directory.", file=sys.stderr)
        return 2

    findings = run_validation(args.root)
    for finding in findings:
        print(finding.format())

    errors = sum(1 for f in findings if f.severity == "ERROR")
    warnings = sum(1 for f in findings if f.severity == "WARNING")
    print(f"Plugin validation summary: {errors} error(s), {warnings} warning(s).")
    if errors > 0 or (args.strict and warnings > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
