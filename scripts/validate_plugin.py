#!/usr/bin/env python3
"""Validate Antigravity plugin manifest, compatibility contract, rules budget, skills, agents, and hooks."""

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
MAX_HOOK_TIMEOUT_SECONDS = 10

ALLOWED_AGENT_TOOLS = frozenset(
    {
        "Read",
        "Grep",
        "Glob",
        "Bash(git status:*)",
        "Bash(git diff:*)",
        "Bash(git log:*)",
    }
)

REQUIRED_AGENT_HEADINGS = (
    "## Persona",
    "## Scope",
    "## Required Standards & Profiles",
    "## Expected Output Format",
    "## File Modification Policy",
    "## Non-Overridable Invariants",
    "## Uncertainty & Escalation Reporting",
)

FORBIDDEN_HOOK_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\.write_text\s*\("), "write_text()"),
    (re.compile(r"\.write_bytes\s*\("), "write_bytes()"),
    (re.compile(r"\bos\.replace\s*\("), "os.replace()"),
    (re.compile(r"\bos\.remove\s*\("), "os.remove()"),
    (re.compile(r"\bshutil\.rmtree\s*\("), "shutil.rmtree()"),
    (re.compile(r"\bshell\s*=\s*True\b"), "shell=True"),
)

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
LINK_RE = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
BACKTICK_PATH_RE = re.compile(r"`((?:core|profiles)/[A-Za-z0-9_./-]+\.md)`")
QUOTED_NORM_PATH_RE = re.compile(r"""["']((?:core|profiles)/[A-Za-z0-9_./-]+\.md)["']""")
HOOK_SCRIPT_RE = re.compile(r"\./hooks/[A-Za-z0-9_.-]+")
BACKTICK_STD_NAME_RE = re.compile(r"`(standards-[a-z0-9-]+)`")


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


def _split_tool_tokens(raw_tools: str) -> list[str]:
    """Split comma-separated tool declarations respecting parentheses."""
    tokens: list[str] = []
    current: list[str] = []
    depth = 0
    for ch in raw_tools:
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        if ch == "," and depth == 0:
            item = "".join(current).strip()
            if item:
                tokens.append(item)
            current = []
        else:
            current.append(ch)
    tail = "".join(current).strip()
    if tail:
        tokens.append(tail)
    return tokens


def _extract_personas(root: Path) -> set[str]:
    personas_file = root / "core/PERSONAS.md"
    if not personas_file.is_file():
        return set()
    personas: set[str] = set()
    in_registry = False
    for line in personas_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("## 2. Persona Registry"):
            in_registry = True
            continue
        if in_registry and stripped.startswith("## "):
            break
        if in_registry and stripped.startswith("|") and not stripped.startswith("|---"):
            cols = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cols) >= 2 and cols[0] != "Domain":
                personas.add(cols[1])
    return personas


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


def check_compatibility_json(root: Path, findings: list[PluginFinding]) -> None:
    rel = Path("compatibility.json")
    path = root / rel
    if not path.is_file():
        findings.append(PluginFinding("ERROR", "MISSING_COMPATIBILITY_JSON", rel, "compatibility.json is missing."))
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        findings.append(PluginFinding("ERROR", "INVALID_COMPATIBILITY_JSON", rel, f"Invalid JSON: {exc}"))
        return
    if not isinstance(data, dict):
        findings.append(
            PluginFinding("ERROR", "INVALID_COMPATIBILITY_JSON", rel, "compatibility.json root must be an object.")
        )
        return

    for req_key in (
        "schemaVersion",
        "pluginVersion",
        "standardsVersion",
        "minAntigravityVersion",
        "requiredCapabilities",
        "deprecationPolicy",
        "profileCompatibility",
    ):
        if req_key not in data:
            findings.append(
                PluginFinding("ERROR", "MISSING_COMPAT_FIELD", rel, f"Missing required field '{req_key}'.")
            )

    version_file = root / "VERSION"
    repo_version = version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else None
    for v_key in ("pluginVersion", "standardsVersion"):
        val = data.get(v_key)
        if not isinstance(val, str) or not SEMVER_RE.match(val):
            findings.append(PluginFinding("ERROR", "INVALID_COMPAT_VERSION", rel, f"Invalid SemVer '{v_key}': {val!r}."))
        elif repo_version and val != repo_version:
            findings.append(
                PluginFinding(
                    "ERROR",
                    "COMPAT_VERSION_MISMATCH",
                    rel,
                    f"compatibility.json {v_key} '{val}' does not match VERSION '{repo_version}'.",
                )
            )

    min_agy = data.get("minAntigravityVersion")
    if min_agy is not None and (not isinstance(min_agy, str) or not SEMVER_RE.match(min_agy)):
        findings.append(
            PluginFinding("ERROR", "INVALID_COMPAT_VERSION", rel, f"Invalid minAntigravityVersion: {min_agy!r}.")
        )

    caps = data.get("requiredCapabilities")
    if not isinstance(caps, list) or not caps or any(not isinstance(c, str) or not c.strip() for c in caps):
        findings.append(
            PluginFinding("ERROR", "INVALID_COMPAT_FIELD", rel, "requiredCapabilities must be a non-empty string list.")
        )

    prof_map = data.get("profileCompatibility")
    if not isinstance(prof_map, dict):
        findings.append(
            PluginFinding("ERROR", "INVALID_COMPAT_FIELD", rel, "profileCompatibility must be an object.")
        )
        return

    profiles_dir = root / "profiles"
    actual_profiles = (
        {p.relative_to(root).as_posix() for p in sorted(profiles_dir.rglob("*.md"))}
        if profiles_dir.is_dir()
        else set()
    )
    declared_profiles = set(prof_map.keys())
    for missing in sorted(actual_profiles - declared_profiles):
        findings.append(
            PluginFinding(
                "ERROR",
                "COMPAT_UNREGISTERED_PROFILE",
                rel,
                f"Profile '{missing}' exists on disk but is missing from profileCompatibility.",
            )
        )
    for stale in sorted(declared_profiles - actual_profiles):
        findings.append(
            PluginFinding(
                "ERROR",
                "COMPAT_STALE_PROFILE",
                rel,
                f"profileCompatibility entry '{stale}' does not exist on disk.",
            )
        )

    known_personas = _extract_personas(root)
    for prof_path, meta in sorted(prof_map.items()):
        if not isinstance(meta, dict):
            findings.append(
                PluginFinding("ERROR", "INVALID_COMPAT_PROFILE", rel, f"Entry '{prof_path}' must be an object.")
            )
            continue
        persona = meta.get("persona")
        if known_personas and persona not in known_personas:
            findings.append(
                PluginFinding(
                    "ERROR",
                    "COMPAT_UNKNOWN_PERSONA",
                    rel,
                    f"Entry '{prof_path}' declares unknown persona '{persona}'.",
                )
            )
        companions = meta.get("companions")
        if not isinstance(companions, list):
            findings.append(
                PluginFinding("ERROR", "INVALID_COMPAT_PROFILE", rel, f"Entry '{prof_path}' companions must be a list.")
            )
        else:
            for comp in companions:
                if comp not in actual_profiles:
                    findings.append(
                        PluginFinding(
                            "ERROR",
                            "COMPAT_MISSING_COMPANION",
                            rel,
                            f"Entry '{prof_path}' references missing companion '{comp}'.",
                        )
                    )


def check_rules(root: Path, skill_names: set[str], agent_names: set[str], findings: list[PluginFinding]) -> None:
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

    # Verify capability roster lines in rules/AGENTS.md stay synchronized with skills/ and agents/.
    for line in text.splitlines():
        if "**Skills:**" in line:
            listed_skills = set(BACKTICK_STD_NAME_RE.findall(line))
            if skill_names and listed_skills != skill_names:
                findings.append(
                    PluginFinding(
                        "ERROR",
                        "RULE_SKILL_ROSTER_MISMATCH",
                        rel,
                        f"Listed skills {sorted(listed_skills)} do not match discovered {sorted(skill_names)}.",
                    )
                )
        if "specialist agents:**" in line.lower():
            listed_agents = set(BACKTICK_STD_NAME_RE.findall(line))
            if agent_names and listed_agents != agent_names:
                findings.append(
                    PluginFinding(
                        "ERROR",
                        "RULE_AGENT_ROSTER_MISMATCH",
                        rel,
                        f"Listed agents {sorted(listed_agents)} do not match discovered {sorted(agent_names)}.",
                    )
                )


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


def check_skills(root: Path, findings: list[PluginFinding]) -> set[str]:
    skills_dir = root / "skills"
    discovered: set[str] = set()
    if not skills_dir.is_dir():
        findings.append(PluginFinding("ERROR", "MISSING_SKILLS_DIR", Path("skills"), "skills/ directory is missing."))
        return discovered
    skill_dirs = sorted(p for p in skills_dir.iterdir() if p.is_dir())
    if not skill_dirs:
        findings.append(PluginFinding("ERROR", "NO_SKILLS_FOUND", Path("skills"), "No skills found under skills/."))
        return discovered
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
        else:
            discovered.add(name)
        if not desc:
            findings.append(PluginFinding("ERROR", "MISSING_SKILL_DESCRIPTION", rel, "Skill description is required."))
        check_references(root, rel, text, findings)
    return discovered


def check_agents(root: Path, findings: list[PluginFinding]) -> set[str]:
    agents_dir = root / "agents"
    discovered: set[str] = set()
    if not agents_dir.is_dir():
        findings.append(PluginFinding("ERROR", "MISSING_AGENTS_DIR", Path("agents"), "agents/ directory is missing."))
        return discovered
    agent_files = sorted(agents_dir.glob("*.md"))
    if not agent_files:
        findings.append(PluginFinding("ERROR", "NO_AGENTS_FOUND", Path("agents"), "No agent files found under agents/."))
        return discovered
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
        else:
            discovered.add(name)
        if not desc:
            findings.append(PluginFinding("ERROR", "MISSING_AGENT_DESCRIPTION", rel, "Agent description is required."))
        if not tools:
            findings.append(PluginFinding("ERROR", "MISSING_AGENT_TOOLS", rel, "Agent tools field is required."))
        else:
            tokens = _split_tool_tokens(tools)
            disallowed = [tok for tok in tokens if tok not in ALLOWED_AGENT_TOOLS]
            if disallowed:
                findings.append(
                    PluginFinding(
                        "ERROR",
                        "AGENT_DISALLOWED_TOOL",
                        rel,
                        f"Specialist agent must be read-only; disallowed tool(s): {', '.join(disallowed)}.",
                    )
                )
        for heading in REQUIRED_AGENT_HEADINGS:
            if heading not in text:
                findings.append(
                    PluginFinding(
                        "ERROR",
                        "AGENT_MISSING_CONTRACT_SECTION",
                        rel,
                        f"Missing required contract section '{heading}'.",
                    )
                )
        check_references(root, rel, text, findings)
    return discovered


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
    if timeout is not None and (
        not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0 or timeout > MAX_HOOK_TIMEOUT_SECONDS
    ):
        findings.append(
            PluginFinding(
                "ERROR",
                "INVALID_HOOK_TIMEOUT",
                rel,
                f"Invalid timeout {timeout!r} (must be integer in 1..{MAX_HOOK_TIMEOUT_SECONDS}).",
            )
        )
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
                    if (
                        not isinstance(group, dict)
                        or not isinstance(group.get("matcher"), str)
                        or not isinstance(group.get("hooks"), list)
                    ):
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

    hooks_dir = root / "hooks"
    if hooks_dir.is_dir():
        for py_file in sorted(hooks_dir.glob("*.py")):
            py_rel = py_file.relative_to(root)
            text = py_file.read_text(encoding="utf-8")
            for match in QUOTED_NORM_PATH_RE.finditer(text):
                ref = match.group(1)
                target = (root / ref).resolve()
                if not target.is_relative_to(root.resolve()) or not target.is_file():
                    findings.append(
                        PluginFinding(
                            "ERROR",
                            "BROKEN_HOOK_REFERENCE",
                            py_rel,
                            f"Referenced path '{ref}' does not exist.",
                        )
                    )
            for pattern, label in FORBIDDEN_HOOK_PATTERNS:
                if pattern.search(text):
                    findings.append(
                        PluginFinding(
                            "ERROR",
                            "HOOK_FORBIDDEN_OPERATION",
                            py_rel,
                            f"Read-only hook module must not use '{label}'.",
                        )
                    )


def run_validation(root: Path) -> list[PluginFinding]:
    findings: list[PluginFinding] = []
    check_plugin_json(root, findings)
    check_compatibility_json(root, findings)
    skill_names = check_skills(root, findings)
    agent_names = check_agents(root, findings)
    check_rules(root, skill_names, agent_names, findings)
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
