"""Unit tests for scripts/bump_version.py."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from bump_version import (
    bump_semver,
    determine_bump_type,
    format_release_notes,
    main,
    parse_commit,
    sync_version_files,
)


def init_git_repo(root: Path, initial_version: str = "1.0.0") -> None:
    """Initialize a temp git repo with valid version files and a vX.Y.Z tag."""
    (root / "VERSION").write_text(f"{initial_version}\n", encoding="utf-8")
    (root / ".release-please-manifest.json").write_text(
        json.dumps({".": initial_version}, indent=2) + "\n",
        encoding="utf-8",
    )
    (root / "plugin.json").write_text(
        json.dumps({"name": "engineering-standards", "version": initial_version}, indent=2) + "\n",
        encoding="utf-8",
    )
    (root / "compatibility.json").write_text(
        json.dumps(
            {
                "schemaVersion": "1.0",
                "pluginVersion": initial_version,
                "standardsVersion": initial_version,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    core_dir = root / "core"
    core_dir.mkdir(parents=True, exist_ok=True)
    for name in ("ENGINEERING.md", "PERSONAS.md", "WORKFLOW.md", "QUALITY-GATES.md"):
        (core_dir / name).write_text(
            f"# {name}\n\n**Version:** {initial_version} <!-- x-release-please-version -->  \n",
            encoding="utf-8",
        )
    (root / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [{initial_version}] - 2026-11-20\n\n### Added\n- Initial release.\n",
        encoding="utf-8",
    )

    subprocess.run(["git", "init", "-b", "master"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "chore: initial commit"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "tag", f"v{initial_version}"], cwd=root, check=True, capture_output=True)


def add_commit(root: Path, message: str, filename: str = "note.txt") -> None:
    """Append a line to a file and commit it."""
    path = root / filename
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    path.write_text(existing + message + "\n", encoding="utf-8")
    subprocess.run(["git", "add", filename], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", message], cwd=root, check=True, capture_output=True)


class BumpVersionTests(unittest.TestCase):
    """Tests for Conventional Commit parsing, SemVer math, file sync, and CLI."""

    def test_bump_semver_rules(self) -> None:
        self.assertEqual(bump_semver("1.2.3", "patch"), "1.2.4")
        self.assertEqual(bump_semver("1.2.3", "minor"), "1.3.0")
        self.assertEqual(bump_semver("1.2.3", "major"), "2.0.0")
        self.assertEqual(bump_semver("1.2.3", "none"), "1.2.3")

    def test_determine_bump_type_precedence(self) -> None:
        self.assertEqual(determine_bump_type([parse_commit("a", "chore: update docs")]), "none")
        self.assertEqual(determine_bump_type([parse_commit("a", "chore(release): v1.0.1 [skip ci]")]), "none")
        self.assertEqual(determine_bump_type([parse_commit("a", "fix: handle empty input")]), "patch")
        self.assertEqual(
            determine_bump_type([parse_commit("a", "fix: bug"), parse_commit("b", "feat(hooks): add guard")]),
            "minor",
        )
        self.assertEqual(
            determine_bump_type([parse_commit("a", "feat: add"), parse_commit("b", "feat!: remove old api")]),
            "major",
        )
        self.assertEqual(
            determine_bump_type([parse_commit("a", "fix: ok", "BREAKING CHANGE: drop python 3.9")]),
            "major",
        )

    def test_format_release_notes_groups_sections(self) -> None:
        commits = [
            parse_commit("1111111aaa", "feat(hooks): add git state helper"),
            parse_commit("2222222bbb", "fix: preserve header suffix"),
            parse_commit("3333333ccc", "chore(release): v1.1.0 [skip ci]"),
        ]
        notes = format_release_notes(commits)
        self.assertIn("### Added", notes)
        self.assertIn("**hooks:** add git state helper (1111111)", notes)
        self.assertIn("### Fixed", notes)
        self.assertIn("preserve header suffix (2222222)", notes)
        self.assertNotIn("chore(release)", notes)

    def test_sync_version_files_updates_all_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git_repo(root, "1.0.0")
            updated = sync_version_files(
                root=root,
                new_version="1.1.0",
                release_date="2026-12-26",
                notes="### Added\n- New feature (abcdef1)",
                dry_run=False,
            )
            self.assertEqual(len(updated), 9)
            self.assertEqual((root / "VERSION").read_text(encoding="utf-8").strip(), "1.1.0")
            self.assertEqual(
                json.loads((root / ".release-please-manifest.json").read_text(encoding="utf-8"))["."],
                "1.1.0",
            )
            self.assertEqual(json.loads((root / "plugin.json").read_text(encoding="utf-8"))["version"], "1.1.0")
            compat = json.loads((root / "compatibility.json").read_text(encoding="utf-8"))
            self.assertEqual(compat["pluginVersion"], "1.1.0")
            self.assertEqual(compat["standardsVersion"], "1.1.0")
            for name in ("ENGINEERING.md", "PERSONAS.md", "WORKFLOW.md", "QUALITY-GATES.md"):
                content = (root / "core" / name).read_text(encoding="utf-8")
                self.assertIn("**Version:** 1.1.0 <!-- x-release-please-version -->", content)
            changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertIn("## [1.1.0] - 2026-12-26", changelog)
            self.assertLess(changelog.index("## [1.1.0]"), changelog.index("## [1.0.0]"))

    def test_cli_auto_bump_and_github_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git_repo(root, "1.0.0")
            add_commit(root, "fix: patch issue")
            add_commit(root, "feat: add auto bump")
            gh_out = root / "gh_output.txt"
            notes_out = root / "notes.md"

            code = main(
                [
                    "--root",
                    str(root),
                    "--bump",
                    "auto",
                    "--date",
                    "2026-12-26",
                    "--github-output",
                    str(gh_out),
                    "--notes-file",
                    str(notes_out),
                ]
            )
            self.assertEqual(code, 0)
            self.assertEqual((root / "VERSION").read_text(encoding="utf-8").strip(), "1.1.0")
            out_text = gh_out.read_text(encoding="utf-8")
            self.assertIn("bumped=true\n", out_text)
            self.assertIn("old_version=1.0.0\n", out_text)
            self.assertIn("new_version=1.1.0\n", out_text)
            self.assertIn("tag_name=v1.1.0\n", out_text)
            self.assertIn("bump_type=minor\n", out_text)
            self.assertIn("add auto bump", notes_out.read_text(encoding="utf-8"))

    def test_cli_dry_run_does_not_modify_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git_repo(root, "1.0.0")
            add_commit(root, "fix: quick fix")
            code = main(["--root", str(root), "--bump", "auto", "--dry-run"])
            self.assertEqual(code, 0)
            self.assertEqual((root / "VERSION").read_text(encoding="utf-8").strip(), "1.0.0")

    def test_cli_skips_when_only_chore_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git_repo(root, "1.0.0")
            add_commit(root, "chore: tidy docs")
            gh_out = root / "gh_output.txt"
            code = main(["--root", str(root), "--bump", "auto", "--github-output", str(gh_out)])
            self.assertEqual(code, 0)
            self.assertEqual((root / "VERSION").read_text(encoding="utf-8").strip(), "1.0.0")
            self.assertIn("bumped=false\n", gh_out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
