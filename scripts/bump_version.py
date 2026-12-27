#!/usr/bin/env python3
"""Compute the next SemVer version from Conventional Commits and sync repo version files."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
TAG_RE = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
CONVENTIONAL_RE = re.compile(
    r"^(?P<type>[a-zA-Z]+)(?:\((?P<scope>[^)]+)\))?(?P<breaking>!)?: (?P<desc>.+)$"
)
BREAKING_FOOTER_RE = re.compile(r"^BREAKING[ -]CHANGE:\s*(.+)$", re.MULTILINE)
CORE_VERSION_RE = re.compile(r"^(\*\*Version:\*\*\s*)([^\s]+)(.*)$", re.MULTILINE)

CORE_FILES = (
    Path("core/ENGINEERING.md"),
    Path("core/PERSONAS.md"),
    Path("core/WORKFLOW.md"),
    Path("core/QUALITY-GATES.md"),
)

BUMP_ORDER = {"none": 0, "patch": 1, "minor": 2, "major": 3}

SECTION_MAP = (
    ("breaking", "Breaking Changes"),
    ("feat", "Added"),
    ("fix", "Fixed"),
    ("perf", "Performance"),
    ("revert", "Reverted"),
)

RECORD_SEP = "\x1e"
FIELD_SEP = "\x1f"


@dataclass(frozen=True)
class CommitInfo:
    """Parsed Conventional Commit metadata."""

    sha: str
    subject: str
    body: str
    commit_type: str | None
    scope: str | None
    description: str
    breaking: bool
    breaking_note: str | None


def parse_semver(version: str) -> tuple[int, int, int]:
    """Parse a strict MAJOR.MINOR.PATCH string."""
    match = SEMVER_RE.match(version.strip())
    if not match:
        raise ValueError(f"Invalid SemVer version: {version!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def bump_semver(version: str, bump_type: str) -> str:
    """Compute the next SemVer version for bump_type in {none, patch, minor, major}."""
    major, minor, patch = parse_semver(version)
    if bump_type == "major":
        return f"{major + 1}.0.0"
    if bump_type == "minor":
        return f"{major}.{minor + 1}.0"
    if bump_type == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if bump_type == "none":
        return f"{major}.{minor}.{patch}"
    raise ValueError(f"Unsupported bump type: {bump_type!r}")


def parse_commit(sha: str, subject: str, body: str = "") -> CommitInfo:
    """Parse a single commit subject and body according to Conventional Commits."""
    subject = subject.strip()
    body = body.strip()
    match = CONVENTIONAL_RE.match(subject)
    breaking_match = BREAKING_FOOTER_RE.search(body)
    breaking_note = breaking_match.group(1).strip() if breaking_match else None

    if not match:
        return CommitInfo(
            sha=sha,
            subject=subject,
            body=body,
            commit_type=None,
            scope=None,
            description=subject,
            breaking=bool(breaking_match),
            breaking_note=breaking_note,
        )

    commit_type = match.group("type").lower()
    scope = match.group("scope")
    desc = match.group("desc").strip()
    is_breaking = bool(match.group("breaking")) or bool(breaking_match)
    return CommitInfo(
        sha=sha,
        subject=subject,
        body=body,
        commit_type=commit_type,
        scope=scope,
        description=desc,
        breaking=is_breaking,
        breaking_note=breaking_note or (desc if is_breaking else None),
    )


def determine_bump_type(commits: list[CommitInfo]) -> str:
    """Determine the highest SemVer bump warranted by a list of commits."""
    highest = "none"
    for commit in commits:
        if commit.subject.startswith("chore(release):"):
            continue
        candidate = "none"
        if commit.breaking:
            candidate = "major"
        elif commit.commit_type == "feat":
            candidate = "minor"
        elif commit.commit_type in {"fix", "perf", "revert"}:
            candidate = "patch"
        if BUMP_ORDER[candidate] > BUMP_ORDER[highest]:
            highest = candidate
    return highest


def format_release_notes(commits: list[CommitInfo]) -> str:
    """Format categorized Markdown release notes from Conventional Commits."""
    buckets: dict[str, list[str]] = {key: [] for key, _ in SECTION_MAP}
    for commit in commits:
        if commit.subject.startswith("chore(release):"):
            continue
        short_sha = commit.sha[:7] if commit.sha else ""
        suffix = f" ({short_sha})" if short_sha else ""
        scope_prefix = f"**{commit.scope}:** " if commit.scope else ""
        if commit.breaking:
            text = commit.breaking_note or commit.description
            buckets["breaking"].append(f"- {scope_prefix}{text}{suffix}")
        elif commit.commit_type in buckets:
            buckets[commit.commit_type].append(f"- {scope_prefix}{commit.description}{suffix}")

    lines: list[str] = []
    for key, heading in SECTION_MAP:
        items = buckets[key]
        if items:
            if lines:
                lines.append("")
            lines.append(f"### {heading}")
            lines.extend(items)
    if not lines:
        return "### Maintenance\n- Version bump release."
    return "\n".join(lines)


def run_git(root: Path, args: list[str]) -> str:
    """Run a git command safely without shell interpolation."""
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def find_latest_semver_tag(root: Path, to_ref: str) -> str | None:
    """Return the latest reachable vX.Y.Z tag from to_ref, or None if none exist."""
    try:
        output = run_git(root, ["tag", "--merged", to_ref, "--sort=-v:refname", "--list", "v*"])
    except subprocess.CalledProcessError:
        return None
    for line in output.splitlines():
        tag = line.strip()
        if TAG_RE.match(tag):
            return tag
    return None


def collect_commits(root: Path, from_ref: str | None, to_ref: str) -> list[CommitInfo]:
    """Collect and parse commits in (from_ref..to_ref], or all reachable from to_ref."""
    rev_range = f"{from_ref}..{to_ref}" if from_ref else to_ref
    fmt = f"%H{FIELD_SEP}%s{FIELD_SEP}%b{RECORD_SEP}"
    output = run_git(root, ["log", rev_range, f"--format={fmt}"])
    commits: list[CommitInfo] = []
    for raw_record in output.split(RECORD_SEP):
        record = raw_record.strip("\n\r")
        if not record:
            continue
        parts = record.split(FIELD_SEP, 2)
        if len(parts) < 2:
            continue
        sha = parts[0].strip()
        subject = parts[1].strip()
        body = parts[2] if len(parts) > 2 else ""
        commits.append(parse_commit(sha, subject, body))
    return commits


def update_changelog(changelog_path: Path, new_version: str, release_date: str, notes: str) -> str:
    """Insert a new release section above the first existing version entry in CHANGELOG.md."""
    entry = f"## [{new_version}] - {release_date}\n\n{notes}\n"
    if not changelog_path.is_file():
        return f"# Changelog\n\n{entry}"

    content = changelog_path.read_text(encoding="utf-8")
    match = re.search(r"^## \[", content, flags=re.MULTILINE)
    if match:
        return f"{content[:match.start()]}{entry}\n{content[match.start():]}"
    separator = "\n\n" if content and not content.endswith("\n\n") else ""
    if content.endswith("\n") and not content.endswith("\n\n"):
        separator = "\n"
    return f"{content}{separator}{entry}"


def sync_version_files(
    root: Path,
    new_version: str,
    release_date: str,
    notes: str,
    dry_run: bool = False,
) -> list[Path]:
    """Validate and update all synchronized version files atomically in memory before writing."""
    parse_semver(new_version)
    planned_writes: list[tuple[Path, str]] = []

    version_path = root / "VERSION"
    if not version_path.is_file():
        raise FileNotFoundError(f"Required version file missing: {version_path}")
    planned_writes.append((version_path, f"{new_version}\n"))

    manifest_path = root / ".release-please-manifest.json"
    if manifest_path.is_file():
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest_data, dict):
            raise ValueError(f"Expected JSON object in {manifest_path}")
        manifest_data["."] = new_version
        planned_writes.append((manifest_path, json.dumps(manifest_data, indent=2) + "\n"))

    plugin_path = root / "plugin.json"
    if plugin_path.is_file():
        plugin_data = json.loads(plugin_path.read_text(encoding="utf-8"))
        if not isinstance(plugin_data, dict):
            raise ValueError(f"Expected JSON object in {plugin_path}")
        plugin_data["version"] = new_version
        planned_writes.append((plugin_path, json.dumps(plugin_data, indent=2) + "\n"))

    compat_path = root / "compatibility.json"
    if compat_path.is_file():
        compat_data = json.loads(compat_path.read_text(encoding="utf-8"))
        if not isinstance(compat_data, dict):
            raise ValueError(f"Expected JSON object in {compat_path}")
        compat_data["pluginVersion"] = new_version
        compat_data["standardsVersion"] = new_version
        planned_writes.append((compat_path, json.dumps(compat_data, indent=2) + "\n"))

    for rel in CORE_FILES:
        core_path = root / rel
        if not core_path.is_file():
            continue
        text = core_path.read_text(encoding="utf-8")
        updated, count = CORE_VERSION_RE.subn(rf"\g<1>{new_version}\g<3>", text, count=1)
        if count != 1:
            raise ValueError(f"Could not find '**Version:**' header in {core_path}")
        planned_writes.append((core_path, updated))

    changelog_path = root / "CHANGELOG.md"
    if changelog_path.is_file():
        updated_changelog = update_changelog(changelog_path, new_version, release_date, notes)
        planned_writes.append((changelog_path, updated_changelog))

    if not dry_run:
        for path, content in planned_writes:
            path.write_text(content, encoding="utf-8")

    return [path for path, _ in planned_writes]


def write_github_outputs(output_path: Path, values: dict[str, str]) -> None:
    """Append single-line key=value outputs to the GitHub Actions output file."""
    with output_path.open("a", encoding="utf-8") as fh:
        for key, value in values.items():
            clean_val = value.replace("\n", " ").replace("\r", " ")
            fh.write(f"{key}={clean_val}\n")


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(
        description="Compute the next SemVer version from Conventional Commits and sync version files."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path (default: .)")
    parser.add_argument("--from-ref", default=None, help="Starting git ref (default: latest reachable vX.Y.Z tag)")
    parser.add_argument("--to-ref", default="HEAD", help="Ending git ref (default: HEAD)")
    parser.add_argument(
        "--bump",
        choices=("auto", "major", "minor", "patch"),
        default="auto",
        help="Bump mode (default: auto)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Compute bump without modifying files")
    parser.add_argument("--date", default=None, help="Release date YYYY-MM-DD (default: UTC today)")
    parser.add_argument("--notes-file", type=Path, default=None, help="Write generated Markdown release notes here")
    parser.add_argument(
        "--github-output",
        type=Path,
        default=None,
        help="Append bump metadata to the given GitHub Actions output file",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    version_path = root / "VERSION"
    if not version_path.is_file():
        print(f"Error: VERSION file not found at {version_path}", file=sys.stderr)
        return 1

    try:
        current_version = version_path.read_text(encoding="utf-8").strip()
        parse_semver(current_version)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    from_ref = args.from_ref if args.from_ref is not None else find_latest_semver_tag(root, args.to_ref)
    try:
        commits = collect_commits(root, from_ref, args.to_ref)
    except subprocess.CalledProcessError as exc:
        print(f"Error: git log failed: {exc.stderr.strip() or exc}", file=sys.stderr)
        return 1

    bump_type = determine_bump_type(commits) if args.bump == "auto" else args.bump
    if bump_type == "none":
        print(f"No version bump needed from {current_version} (range: {from_ref or '<root>'}..{args.to_ref}).")
        if args.github_output:
            write_github_outputs(
                args.github_output,
                {
                    "bumped": "false",
                    "old_version": current_version,
                    "new_version": current_version,
                    "tag_name": f"v{current_version}",
                    "bump_type": "none",
                },
            )
        return 0

    new_version = bump_semver(current_version, bump_type)
    tag_name = f"v{new_version}"
    release_date = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    notes = format_release_notes(commits)

    try:
        updated_files = sync_version_files(
            root=root,
            new_version=new_version,
            release_date=release_date,
            notes=notes,
            dry_run=args.dry_run,
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"Error: failed to sync version files: {exc}", file=sys.stderr)
        return 1

    if args.notes_file:
        args.notes_file.parent.mkdir(parents=True, exist_ok=True)
        args.notes_file.write_text(notes + "\n", encoding="utf-8")

    if args.github_output:
        write_github_outputs(
            args.github_output,
            {
                "bumped": "true",
                "old_version": current_version,
                "new_version": new_version,
                "tag_name": tag_name,
                "bump_type": bump_type,
            },
        )

    mode = "Dry-run" if args.dry_run else "Updated"
    print(f"{mode}: {current_version} -> {new_version} ({bump_type}, tag {tag_name})")
    for path in updated_files:
        print(f"  - {path.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
