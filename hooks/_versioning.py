#!/usr/bin/env python3
"""Zero-dependency application versioning discovery, drift detection, and recommendation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib
from typing import Any

MAX_READ_BYTES = 256 * 1024
GIT_TIMEOUT_SECONDS = 2

SEMVER_RE = re.compile(
    r"^v?(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<prerelease>[0-9A-Za-z.-]+))?(?:\+(?P<build>[0-9A-Za-z.-]+))?$"
)
CALVER_RE = re.compile(
    r"^v?(?P<year>20\d{2}|[2-9]\d)\.(?P<month>0?[1-9]|1[0-2])(?:\.(?P<patch>0|[1-9]\d*))?(?:[.-][0-9A-Za-z]+)*$"
)
PEP440_RE = re.compile(
    r"^(?:(?P<epoch>\d+)!)?(?P<release>\d+(?:\.\d+)*)"
    r"(?P<pre>(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?(?:\+[0-9A-Za-z.-]+)?$"
)
CORE_MD_VERSION_RE = re.compile(r"^\*\*Version:\*\*\s*([^\s]+)", re.MULTILINE)
CHANGELOG_VERSION_RE = re.compile(
    r"^##\s+\[?v?(?P<ver>(?:\d{4}|\d+)\.\d+(?:\.\d+)?(?:-[0-9A-Za-z.-]+)?)\]?",
    re.MULTILINE,
)
XML_VERSION_RE = re.compile(r"<version>\s*([^<\s]+)\s*</version>")
GRADLE_VERSION_RE = re.compile(r"""^\s*version\s*(?:=)?\s*["']([^"']+)["']""", re.MULTILINE)
DYNAMIC_VERSION_TOKENS = frozenset({"0.0.0", "0.0.0-development", "0.0.0-semantically-released"})


@dataclass(frozen=True)
class VersionSource:
    """Single discovered version declaration in a repository."""

    path: str
    kind: str
    raw_version: str
    normalized: str
    scheme: str
    authoritative: bool = True


@dataclass(frozen=True)
class DriftIssue:
    """Detected inconsistency between version sources."""

    code: str
    severity: str
    message: str
    sources: list[str]


@dataclass(frozen=True)
class Recommendation:
    """Recommended versioning scheme and release setup."""

    scheme: str
    rationale: str
    suggested_automation: str
    scaffold_candidates: list[str]


@dataclass(frozen=True)
class VersioningReport:
    """Complete versioning discovery report for a workspace."""

    root: str
    status: str  # "configured" | "partial" | "unversioned" | "drift"
    detected_scheme: str | None
    primary_version: str | None
    sources: list[VersionSource]
    release_tools: list[str]
    git_tags: list[str]
    latest_git_tag: str | None
    has_changelog: bool
    has_conventional_commits: bool
    drift: list[DriftIssue]
    recommendation: Recommendation

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _safe_read_text(workspace: Path, rel_path: str) -> str | None:
    """Read a workspace-contained file up to MAX_READ_BYTES, rejecting escaping symlinks."""
    try:
        resolved_ws = workspace.resolve()
        candidate = (workspace / rel_path).resolve()
        if not candidate.is_relative_to(resolved_ws) or not candidate.is_file():
            return None
        with candidate.open("rb") as fh:
            data = fh.read(MAX_READ_BYTES + 1)
        if len(data) > MAX_READ_BYTES:
            return None
        return data.decode("utf-8", errors="ignore")
    except OSError:
        return None


def _safe_read_json(workspace: Path, rel_path: str) -> dict[str, Any] | None:
    text = _safe_read_text(workspace, rel_path)
    if text is None:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _safe_exists(workspace: Path, rel_path: str) -> bool:
    try:
        resolved_ws = workspace.resolve()
        candidate = (workspace / rel_path).resolve()
        return candidate.is_relative_to(resolved_ws) and candidate.exists()
    except OSError:
        return False


def _run_git(workspace: Path, args: list[str]) -> str | None:
    """Run a read-only git command safely with a tight timeout."""
    if not (workspace / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def normalize_version(raw: str) -> str:
    """Strip a leading 'v' prefix and surrounding whitespace."""
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned[0] in ("v", "V") and cleaned[1].isdigit():
        return cleaned[1:]
    return cleaned


def classify_scheme(raw: str) -> str:
    """Classify a version string as semver, calver, pep440, or custom."""
    cleaned = raw.strip()
    calver_match = CALVER_RE.match(cleaned)
    if calver_match and len(calver_match.group("year")) == 4:
        return "calver"
    if SEMVER_RE.match(cleaned):
        return "semver"
    if calver_match:
        return "calver"
    if PEP440_RE.match(cleaned):
        return "pep440"
    return "custom"


def _add_source(
    sources: list[VersionSource],
    path: str,
    kind: str,
    raw: str,
    authoritative: bool = True,
) -> None:
    value = raw.strip()
    if not value:
        return
    if value.lower() in DYNAMIC_VERSION_TOKENS:
        authoritative = False
    sources.append(
        VersionSource(
            path=path,
            kind=kind,
            raw_version=value,
            normalized=normalize_version(value),
            scheme=classify_scheme(value),
            authoritative=authoritative,
        )
    )


def _discover_version_file(workspace: Path, sources: list[VersionSource]) -> None:
    text = _safe_read_text(workspace, "VERSION")
    if text is None:
        return
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if first_line:
        _add_source(sources, "VERSION", "version-file", first_line)


def _discover_package_json(workspace: Path, sources: list[VersionSource]) -> None:
    data = _safe_read_json(workspace, "package.json")
    if not data:
        return
    version = data.get("version")
    if isinstance(version, str) and version.strip():
        _add_source(sources, "package.json", "npm", version)


def _discover_pyproject(workspace: Path, sources: list[VersionSource]) -> None:
    text = _safe_read_text(workspace, "pyproject.toml")
    if text is None:
        return
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return
    project = data.get("project")
    if isinstance(project, dict):
        ver = project.get("version")
        if isinstance(ver, str) and ver.strip():
            _add_source(sources, "pyproject.toml", "python-pep621", ver)
    tool = data.get("tool")
    if isinstance(tool, dict):
        poetry = tool.get("poetry")
        if isinstance(poetry, dict):
            ver = poetry.get("version")
            if isinstance(ver, str) and ver.strip():
                _add_source(sources, "pyproject.toml", "python-poetry", ver)


def _discover_cargo(workspace: Path, sources: list[VersionSource]) -> None:
    text = _safe_read_text(workspace, "Cargo.toml")
    if text is None:
        return
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return
    package = data.get("package")
    if isinstance(package, dict):
        ver = package.get("version")
        if isinstance(ver, str) and ver.strip():
            _add_source(sources, "Cargo.toml", "cargo", ver)
    workspace_tbl = data.get("workspace")
    if isinstance(workspace_tbl, dict):
        ws_pkg = workspace_tbl.get("package")
        if isinstance(ws_pkg, dict):
            ver = ws_pkg.get("version")
            if isinstance(ver, str) and ver.strip():
                _add_source(sources, "Cargo.toml", "cargo-workspace", ver)


def _discover_composer(workspace: Path, sources: list[VersionSource]) -> None:
    data = _safe_read_json(workspace, "composer.json")
    if not data:
        return
    ver = data.get("version")
    if isinstance(ver, str) and ver.strip():
        _add_source(sources, "composer.json", "composer", ver)


def _discover_java(workspace: Path, sources: list[VersionSource]) -> None:
    pom = _safe_read_text(workspace, "pom.xml")
    if pom is not None:
        # Strip <parent>...</parent> block so we prefer the project's own <version>.
        stripped = re.sub(r"<parent>.*?</parent>", "", pom, flags=re.DOTALL)
        match = XML_VERSION_RE.search(stripped)
        if match:
            _add_source(sources, "pom.xml", "maven", match.group(1))
    for rel in ("build.gradle", "build.gradle.kts"):
        gradle = _safe_read_text(workspace, rel)
        if gradle is not None:
            match = GRADLE_VERSION_RE.search(gradle)
            if match:
                _add_source(sources, rel, "gradle", match.group(1))


def _discover_app_manifests(workspace: Path, sources: list[VersionSource]) -> None:
    plugin_json = _safe_read_json(workspace, "plugin.json")
    if plugin_json and isinstance(plugin_json.get("version"), str):
        _add_source(sources, "plugin.json", "plugin", plugin_json["version"])

    manifest_json = _safe_read_json(workspace, ".release-please-manifest.json")
    if manifest_json and isinstance(manifest_json.get("."), str):
        _add_source(sources, ".release-please-manifest.json", "release-please-manifest", manifest_json["."])

    for rel in ("tauri.conf.json", "src-tauri/tauri.conf.json"):
        tauri = _safe_read_json(workspace, rel)
        if not tauri:
            continue
        if isinstance(tauri.get("version"), str):
            _add_source(sources, rel, "tauri", tauri["version"])
        elif isinstance(tauri.get("package"), dict) and isinstance(tauri["package"].get("version"), str):
            _add_source(sources, rel, "tauri", tauri["package"]["version"])

    app_json = _safe_read_json(workspace, "app.json")
    if app_json:
        expo = app_json.get("expo")
        if isinstance(expo, dict) and isinstance(expo.get("version"), str):
            _add_source(sources, "app.json", "expo", expo["version"])
        elif isinstance(app_json.get("version"), str):
            _add_source(sources, "app.json", "app-json", app_json["version"])


def _discover_changelog(workspace: Path, sources: list[VersionSource]) -> bool:
    for rel in ("CHANGELOG.md", "changelog.md"):
        text = _safe_read_text(workspace, rel)
        if text is None:
            continue
        for match in CHANGELOG_VERSION_RE.finditer(text):
            ver = match.group("ver")
            if ver.lower() == "unreleased":
                continue
            _add_source(sources, rel, "changelog", ver, authoritative=False)
            break
        return True
    return False


def _discover_release_tools(workspace: Path) -> list[str]:
    tools: list[str] = []
    checks = (
        ("release-please-config.json", "release-please"),
        (".release-please-manifest.json", "release-please"),
        (".changeset/config.json", "changesets"),
        (".releaserc", "semantic-release"),
        (".releaserc.json", "semantic-release"),
        (".releaserc.yml", "semantic-release"),
        (".releaserc.yaml", "semantic-release"),
        (".releaserc.js", "semantic-release"),
        (".releaserc.cjs", "semantic-release"),
        (".goreleaser.yml", "goreleaser"),
        (".goreleaser.yaml", "goreleaser"),
        ("scripts/bump_version.py", "bump_version.py"),
        (".cz.toml", "commitizen"),
        (".bumpversion.cfg", "bumpversion"),
        (".bumpversion.toml", "bump-my-version"),
    )
    for rel, name in checks:
        if _safe_exists(workspace, rel) and name not in tools:
            tools.append(name)

    pyproject = _safe_read_text(workspace, "pyproject.toml") or ""
    if "[tool.semantic_release]" in pyproject and "python-semantic-release" not in tools:
        tools.append("python-semantic-release")
    if "[tool.commitizen]" in pyproject and "commitizen" not in tools:
        tools.append("commitizen")
    if "[tool.bumpversion]" in pyproject and "bump-my-version" not in tools:
        tools.append("bump-my-version")

    workflows_dir = workspace / ".github" / "workflows"
    if workflows_dir.is_dir():
        try:
            for wf in sorted(workflows_dir.iterdir()):
                if not wf.is_file() or wf.suffix not in (".yml", ".yaml"):
                    continue
                text = _safe_read_text(workspace, f".github/workflows/{wf.name}") or ""
                if "release-please" in text and "release-please" not in tools:
                    tools.append("release-please")
                if "bump_version.py" in text and "bump_version.py" not in tools:
                    tools.append("bump_version.py")
                if "semantic-release" in text and "semantic-release" not in tools:
                    tools.append("semantic-release")
                if "changesets/action" in text and "changesets" not in tools:
                    tools.append("changesets")
                if "gh release create" in text and "gh-release" not in tools:
                    tools.append("gh-release")
        except OSError:
            pass

    return tools


def _discover_git_tags(workspace: Path) -> list[str]:
    out = _run_git(workspace, ["tag", "--sort=-creatordate"])
    if not out:
        return []
    return [line.strip() for line in out.splitlines() if line.strip()][:20]


def _detect_conventional_commits(workspace: Path) -> bool:
    out = _run_git(workspace, ["log", "-n", "15", "--pretty=%s"])
    if not out:
        return False
    conv_re = re.compile(r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([^)]+\))?!?: .+")
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    if not lines:
        return False
    matches = sum(1 for line in lines if conv_re.match(line))
    return matches >= max(1, (len(lines) + 1) // 2)


def _detect_drift(
    sources: list[VersionSource],
    git_tags: list[str],
) -> list[DriftIssue]:
    issues: list[DriftIssue] = []
    auth_sources = [s for s in sources if s.authoritative]

    distinct_versions: dict[str, list[str]] = {}
    for src in auth_sources:
        distinct_versions.setdefault(src.normalized, []).append(f"{src.path}={src.raw_version}")
    if len(distinct_versions) > 1:
        summary = ", ".join(f"{ver} ({', '.join(paths)})" for ver, paths in distinct_versions.items())
        issues.append(
            DriftIssue(
                code="VERSION_MISMATCH",
                severity="error",
                message=f"Authoritative version files disagree: {summary}",
                sources=[s.path for s in auth_sources],
            )
        )

    distinct_schemes = {s.scheme for s in auth_sources if s.scheme != "custom"}
    if len(distinct_schemes) > 1:
        issues.append(
            DriftIssue(
                code="SCHEME_MISMATCH",
                severity="warning",
                message=f"Multiple versioning schemes detected across manifests: {', '.join(sorted(distinct_schemes))}",
                sources=[s.path for s in auth_sources],
            )
        )

    changelog_sources = [s for s in sources if s.kind == "changelog"]
    if auth_sources and changelog_sources:
        primary = auth_sources[0].normalized
        latest_cl = changelog_sources[0].normalized
        if latest_cl != primary:
            issues.append(
                DriftIssue(
                    code="CHANGELOG_MISMATCH",
                    severity="warning",
                    message=f"Latest CHANGELOG entry ({latest_cl}) differs from primary version ({primary}).",
                    sources=[auth_sources[0].path, changelog_sources[0].path],
                )
            )

    if auth_sources and git_tags:
        primary = auth_sources[0].normalized
        latest_tag_norm = normalize_version(git_tags[0])
        if classify_scheme(git_tags[0]) != "custom" and latest_tag_norm != primary:
            issues.append(
                DriftIssue(
                    code="TAG_BEHIND_OR_AHEAD",
                    severity="info",
                    message=f"Latest git tag ({git_tags[0]}) differs from primary version ({primary}).",
                    sources=[auth_sources[0].path, "git-tags"],
                )
            )

    return issues


def _build_recommendation(
    workspace: Path,
    sources: list[VersionSource],
    release_tools: list[str],
    has_changelog: bool,
    has_conventional_commits: bool,
    git_tags: list[str],
) -> Recommendation:
    has_pkg_json = _safe_exists(workspace, "package.json")
    has_pyproject = _safe_exists(workspace, "pyproject.toml")
    has_cargo = _safe_exists(workspace, "Cargo.toml")
    has_composer = _safe_exists(workspace, "composer.json")
    has_pom_or_gradle = (
        _safe_exists(workspace, "pom.xml")
        or _safe_exists(workspace, "build.gradle")
        or _safe_exists(workspace, "build.gradle.kts")
    )
    has_version_file = _safe_exists(workspace, "VERSION")
    has_ci = _safe_exists(workspace, ".github/workflows")

    pkg_data = _safe_read_json(workspace, "package.json") or {}
    is_private_app = bool(pkg_data.get("private"))

    if has_pyproject and not has_pkg_json:
        scheme = "SemVer (PEP 440 compatible)"
        rationale = "Python project detected via pyproject.toml; SemVer aligns with PEP 440 release tags."
        automation = "Conventional Commits with python-semantic-release or a bump_version.py GitHub Action"
    elif has_cargo:
        scheme = "SemVer"
        rationale = "Rust crate/workspace detected via Cargo.toml; Cargo enforces SemVer dependency rules."
        automation = "Conventional Commits with release-please or cargo-release + GitHub Releases"
    elif has_pkg_json and not is_private_app:
        scheme = "SemVer"
        rationale = "Publishable Node/TypeScript package detected via package.json; SemVer is ecosystem standard."
        automation = "changesets (for monorepos/libraries) or release-please / semantic-release"
    elif has_pkg_json and is_private_app:
        scheme = "CalVer (YYYY.MM.PATCH) or SemVer"
        rationale = "Private web/app repository detected; CalVer fits date-based continuous deploys, SemVer fits tagged releases."
        automation = "Conventional Commits + automated tag/release workflow (release-please or bump_version.py)"
    elif has_composer or has_pom_or_gradle:
        scheme = "SemVer"
        rationale = "JVM or PHP application detected; SemVer matches Composer/Maven/Gradle conventions."
        automation = "Conventional Commits + GitHub Actions tag & release workflow"
    else:
        scheme = "SemVer"
        rationale = "Default recommendation for libraries, plugins, CLI tools, and versioned repositories."
        automation = "Conventional Commits with a lightweight bump_version.py script and GitHub Release workflow"

    scaffold: list[str] = []
    if not sources and not has_version_file:
        scaffold.append("VERSION")
    if not has_changelog:
        scaffold.append("CHANGELOG.md")
    if not release_tools:
        scaffold.append("scripts/bump_version.py")
    if not release_tools or not has_ci:
        scaffold.append(".github/workflows/release.yml")

    if release_tools and sources:
        automation = f"Keep existing automation ({', '.join(release_tools)})"
    elif has_conventional_commits and not release_tools:
        automation = f"Commit history already uses Conventional Commits; adopt {automation}"
    elif not git_tags and sources:
        rationale += " No git tags found yet; tag the baseline commit (e.g. vX.Y.Z) to anchor release ranges."

    return Recommendation(
        scheme=scheme,
        rationale=rationale,
        suggested_automation=automation,
        scaffold_candidates=scaffold,
    )


def detect_versioning(workspace: Path) -> VersioningReport:
    """Inspect a workspace directory and return a VersioningReport."""
    ws = workspace.resolve()
    sources: list[VersionSource] = []

    _discover_version_file(ws, sources)
    _discover_package_json(ws, sources)
    _discover_pyproject(ws, sources)
    _discover_cargo(ws, sources)
    _discover_composer(ws, sources)
    _discover_java(ws, sources)
    _discover_app_manifests(ws, sources)
    has_changelog = _discover_changelog(ws, sources)
    release_tools = _discover_release_tools(ws)
    git_tags = _discover_git_tags(ws)
    has_conventional = _detect_conventional_commits(ws)

    drift = _detect_drift(sources, git_tags)

    auth_sources = [s for s in sources if s.authoritative]
    primary_version = auth_sources[0].normalized if auth_sources else None
    detected_scheme: str | None = None
    if auth_sources:
        detected_scheme = auth_sources[0].scheme
    elif git_tags:
        detected_scheme = classify_scheme(git_tags[0])

    has_error_drift = any(issue.severity == "error" for issue in drift)
    if has_error_drift:
        status = "drift"
    elif auth_sources and release_tools and has_changelog:
        status = "configured"
    elif auth_sources or git_tags or release_tools:
        status = "partial"
    else:
        status = "unversioned"

    recommendation = _build_recommendation(
        ws,
        sources,
        release_tools,
        has_changelog,
        has_conventional,
        git_tags,
    )

    return VersioningReport(
        root=str(ws),
        status=status,
        detected_scheme=detected_scheme,
        primary_version=primary_version,
        sources=sources,
        release_tools=release_tools,
        git_tags=git_tags,
        latest_git_tag=git_tags[0] if git_tags else None,
        has_changelog=has_changelog,
        has_conventional_commits=has_conventional,
        drift=drift,
        recommendation=recommendation,
    )


def format_session_summary(report: VersioningReport) -> str:
    """Return a concise single-line versioning summary suitable for SessionStart injection."""
    if report.status == "drift":
        err = next((d.message for d in report.drift if d.severity == "error"), "version mismatch detected")
        return f"Versioning drift detected ({err}). Run the standards-versioning skill to inspect and sync."
    if report.status == "configured":
        tools = ", ".join(report.release_tools)
        return (
            f"Versioning detected: {report.detected_scheme or 'custom'} "
            f"({report.primary_version or 'unknown'}, automation: {tools})."
        )
    if report.status == "partial":
        version_label = report.primary_version or report.latest_git_tag or "unknown"
        scheme_label = report.detected_scheme or "custom"
        missing = ", ".join(report.recommendation.scaffold_candidates) or "release automation"
        return (
            f"Versioning partially configured: {scheme_label} ({version_label}); "
            f"missing {missing}. Run the standards-versioning skill for recommendations."
        )
    return (
        f"No application versioning detected. Recommended: {report.recommendation.scheme}. "
        "Run the standards-versioning skill to inspect or scaffold."
    )


def format_report_text(report: VersioningReport) -> str:
    """Render a clear human-readable report for CLI usage."""
    lines = [
        f"Versioning Report: {report.root}",
        f"Status: {report.status}",
        f"Detected scheme: {report.detected_scheme or 'none'}",
        f"Primary version: {report.primary_version or 'none'}",
        f"Latest git tag: {report.latest_git_tag or 'none'}",
        f"CHANGELOG present: {'yes' if report.has_changelog else 'no'}",
        f"Conventional Commits: {'yes' if report.has_conventional_commits else 'no'}",
        f"Release automation: {', '.join(report.release_tools) if report.release_tools else 'none'}",
    ]
    if report.sources:
        lines.append("")
        lines.append("Sources:")
        for src in report.sources:
            role = "authoritative" if src.authoritative else "informational"
            lines.append(f"- {src.path} ({src.kind}, {role}): {src.raw_version} [{src.scheme}]")
    if report.drift:
        lines.append("")
        lines.append("Drift & Warnings:")
        for issue in report.drift:
            lines.append(f"- [{issue.severity.upper()}] {issue.code}: {issue.message}")
    lines.append("")
    lines.append("Recommendation:")
    lines.append(f"- Scheme: {report.recommendation.scheme}")
    lines.append(f"- Rationale: {report.recommendation.rationale}")
    lines.append(f"- Automation: {report.recommendation.suggested_automation}")
    if report.recommendation.scaffold_candidates:
        lines.append(f"- Scaffold candidates: {', '.join(report.recommendation.scaffold_candidates)}")
    return "\n".join(lines)
