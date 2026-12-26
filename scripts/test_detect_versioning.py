#!/usr/bin/env python3
"""Unit tests for application versioning discovery, drift detection, and recommendations."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS_DIR = REPO_ROOT / "hooks"
CLI_SCRIPT = REPO_ROOT / "scripts" / "detect_versioning.py"

if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

from _versioning import classify_scheme, detect_versioning, format_session_summary  # noqa: E402


class ClassifySchemeTests(unittest.TestCase):
    def test_classifies_semver_calver_pep440_and_custom(self) -> None:
        self.assertEqual(classify_scheme("1.2.3"), "semver")
        self.assertEqual(classify_scheme("v2.0.0-rc.1"), "semver")
        self.assertEqual(classify_scheme("2026.12.1"), "calver")
        self.assertEqual(classify_scheme("2026.05"), "calver")
        self.assertEqual(classify_scheme("1.0.0a1"), "pep440")
        self.assertEqual(classify_scheme("1.2.3.post1"), "pep440")
        self.assertEqual(classify_scheme("nightly-build"), "custom")


class DetectVersioningTests(unittest.TestCase):
    def test_unversioned_repo_gets_semver_recommendation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            report = detect_versioning(ws)
            self.assertEqual(report.status, "unversioned")
            self.assertIsNone(report.primary_version)
            self.assertEqual(report.recommendation.scheme, "SemVer")
            self.assertIn("VERSION", report.recommendation.scaffold_candidates)
            self.assertIn("CHANGELOG.md", report.recommendation.scaffold_candidates)
            self.assertIn("scripts/bump_version.py", report.recommendation.scaffold_candidates)
            self.assertIn(".github/workflows/release.yml", report.recommendation.scaffold_candidates)
            self.assertIn("No application versioning detected", format_session_summary(report))

    def test_configured_repo_with_changelog_and_release_tool(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "VERSION").write_text("1.4.0\n", encoding="utf-8")
            (ws / "plugin.json").write_text(json.dumps({"version": "1.4.0"}), encoding="utf-8")
            (ws / "CHANGELOG.md").write_text("# Changelog\n\n## [1.4.0] - 2026-12-26\n", encoding="utf-8")
            (ws / "scripts").mkdir()
            (ws / "scripts/bump_version.py").write_text("# bump\n", encoding="utf-8")
            report = detect_versioning(ws)
            self.assertEqual(report.status, "configured")
            self.assertEqual(report.primary_version, "1.4.0")
            self.assertEqual(report.detected_scheme, "semver")
            self.assertEqual(report.drift, [])
            self.assertIn("bump_version.py", report.release_tools)
            self.assertIn("Versioning detected: semver (1.4.0", format_session_summary(report))

    def test_detects_version_mismatch_drift_and_cli_fail_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "VERSION").write_text("1.2.0\n", encoding="utf-8")
            (ws / "package.json").write_text(json.dumps({"name": "demo", "version": "1.3.0"}), encoding="utf-8")
            report = detect_versioning(ws)
            self.assertEqual(report.status, "drift")
            self.assertTrue(any(d.code == "VERSION_MISMATCH" and d.severity == "error" for d in report.drift))
            self.assertIn("drift detected", format_session_summary(report))

            proc = subprocess.run(
                [sys.executable, str(CLI_SCRIPT), "--root", str(ws), "--format", "json", "--fail-on-drift"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "drift")

    def test_detects_private_npm_app_recommends_calver_or_semver(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "package.json").write_text(
                json.dumps({"name": "web-app", "private": True, "version": "0.1.0"}),
                encoding="utf-8",
            )
            report = detect_versioning(ws)
            self.assertEqual(report.status, "partial")
            self.assertIn("CalVer", report.recommendation.scheme)

    def test_detects_pyproject_and_cargo_and_maven_and_gradle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws_py = Path(tmp) / "py"
            ws_py.mkdir()
            (ws_py / "pyproject.toml").write_text('[project]\nname = "svc"\nversion = "2.1.0"\n', encoding="utf-8")
            r_py = detect_versioning(ws_py)
            self.assertEqual(r_py.primary_version, "2.1.0")
            self.assertIn("PEP 440", r_py.recommendation.scheme)

            ws_rs = Path(tmp) / "rs"
            ws_rs.mkdir()
            (ws_rs / "Cargo.toml").write_text('[package]\nname = "app"\nversion = "0.4.2"\n', encoding="utf-8")
            r_rs = detect_versioning(ws_rs)
            self.assertEqual(r_rs.primary_version, "0.4.2")
            self.assertEqual(r_rs.detected_scheme, "semver")

            ws_mvn = Path(tmp) / "mvn"
            ws_mvn.mkdir()
            (ws_mvn / "pom.xml").write_text(
                "<project><parent><version>3.2.0</version></parent><version>1.5.0</version></project>",
                encoding="utf-8",
            )
            r_mvn = detect_versioning(ws_mvn)
            self.assertEqual(r_mvn.primary_version, "1.5.0")

            ws_gradle = Path(tmp) / "gradle"
            ws_gradle.mkdir()
            (ws_gradle / "build.gradle.kts").write_text('version = "0.9.1"\n', encoding="utf-8")
            r_gradle = detect_versioning(ws_gradle)
            self.assertEqual(r_gradle.primary_version, "0.9.1")

    def test_detects_changelog_mismatch_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "VERSION").write_text("2.0.0\n", encoding="utf-8")
            (ws / "CHANGELOG.md").write_text("## [Unreleased]\n\n## [1.9.0] - 2026-10-01\n", encoding="utf-8")
            report = detect_versioning(ws)
            self.assertTrue(any(d.code == "CHANGELOG_MISMATCH" and d.severity == "warning" for d in report.drift))


    def test_detects_git_tags_and_conventional_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            subprocess.run(["git", "init", "-b", "master"], cwd=str(ws), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(ws), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=str(ws), check=True, capture_output=True)
            (ws / "VERSION").write_text("1.0.0\n", encoding="utf-8")
            subprocess.run(["git", "add", "VERSION"], cwd=str(ws), check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "feat: initial release"], cwd=str(ws), check=True, capture_output=True)
            subprocess.run(["git", "tag", "v1.0.0"], cwd=str(ws), check=True, capture_output=True)

            report = detect_versioning(ws)
            self.assertEqual(report.latest_git_tag, "v1.0.0")
            self.assertTrue(report.has_conventional_commits)
            self.assertEqual(report.drift, [])


if __name__ == "__main__":
    unittest.main()
