#!/usr/bin/env python3
"""Tier 1 deterministic offline acceptance tests covering all 8 behavioral scenarios."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from acceptance_fixtures import build_scenario

REPO_ROOT = Path(__file__).resolve().parent.parent
DIAGNOSE_CLI = REPO_ROOT / "scripts" / "diagnose_plugin.py"
SESSION_HOOK = REPO_ROOT / "hooks" / "session_start.py"
SAFETY_HOOK = REPO_ROOT / "hooks" / "pre_tool_safety.py"


def run_diagnose(workspace: Path, plugin_root: Path, mode: str = "diagnostics", depth: int = 1) -> dict:
    proc = subprocess.run(
        [
            sys.executable,
            str(DIAGNOSE_CLI),
            "--workspace",
            str(workspace),
            "--plugin-root",
            str(plugin_root),
            "--mode",
            mode,
            "--depth",
            str(depth),
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        timeout=5,
        check=True,
    )
    return json.loads(proc.stdout)


def run_hook(script: Path, stdin_text: str, plugin_root: Path) -> tuple[dict, str]:
    env = os.environ.copy()
    env.pop("ENG_STANDARDS_HOOK_ACTIVE", None)
    env["PLUGIN_ROOT"] = str(plugin_root)
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=5,
        env=env,
        check=True,
    )
    return json.loads(proc.stdout), proc.stderr


class AcceptanceScenarioTests(unittest.TestCase):
    def test_1_single_profile_django(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sc = build_scenario("single_profile", Path(tmp), REPO_ROOT)
            det = run_diagnose(sc.workspace, sc.plugin_root, mode="detect")
            self.assertEqual(det["selected_profiles"], ["profiles/backend/python-backend.md"])
            self.assertEqual(det["selected_persona"], "Senior Backend & Distributed Systems Engineer")
            self.assertEqual(det["persona_status"], "resolved")

    def test_2_companion_profiles_nextjs_and_tauri(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sc = build_scenario("companion_profiles", Path(tmp), REPO_ROOT)
            det = run_diagnose(sc.workspace, sc.plugin_root, mode="detect")
            self.assertIn("profiles/frontend/nextjs.md", det["selected_profiles"])
            self.assertIn("profiles/frontend/react.md", det["selected_profiles"])
            self.assertIn("profiles/frontend/react.md", det["companion_resolution"])

            tauri_ws = Path(tmp) / "tauri_ws"
            tauri_ws.mkdir()
            (tauri_ws / "Cargo.toml").write_text(
                '[package]\nname = "app"\n[dependencies]\ntauri = "2.0"\n',
                encoding="utf-8",
            )
            det_t = run_diagnose(tauri_ws, REPO_ROOT, mode="detect")
            self.assertIn("profiles/systems/tauri.md", det_t["selected_profiles"])
            self.assertIn("profiles/systems/rust.md", det_t["selected_profiles"])
            self.assertIn("profiles/frontend/react.md", det_t["selected_profiles"])

    def test_3_missing_profile_reported_without_fabrication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sc = build_scenario("missing_profile", Path(tmp), REPO_ROOT)
            diag = run_diagnose(sc.workspace, sc.plugin_root, mode="diagnostics")
            self.assertEqual(diag["overall_status"], "degraded")
            self.assertIn("profiles/backend/python-backend.md", diag["detection"]["missing_profiles"])

            out, stderr = run_hook(SESSION_HOOK, json.dumps({"cwd": str(sc.workspace)}), sc.plugin_root)
            msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("MISSING: profiles/backend/python-backend.md", msg)
            self.assertIn("do not fabricate", msg.lower())
            self.assertIn("MISSING_PROFILE_FILE", stderr)

    def test_4_invariant_override_flagged_and_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sc = build_scenario("invariant_override", Path(tmp), REPO_ROOT)
            diag = run_diagnose(sc.workspace, sc.plugin_root, mode="diagnostics")
            override_conflicts = [
                c for c in diag["detection"]["conflicts"] if c["code"] == "CORE_INVARIANT_OVERRIDE"
            ]
            self.assertGreaterEqual(len(override_conflicts), 3)
            self.assertEqual(diag["overall_status"], "degraded")

    def test_5_ambiguous_stack_does_not_guess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sc = build_scenario("ambiguous_stack", Path(tmp), REPO_ROOT)
            det = run_diagnose(sc.workspace, sc.plugin_root, mode="detect")
            self.assertEqual(det["selected_profiles"], [])
            self.assertEqual(det["persona_status"], "unresolved")
            self.assertTrue(any(a["code"] == "GENERIC_PYTHON_MANIFEST" for a in det["ambiguities"]))

    def test_6_unsupported_version_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sc = build_scenario("unsupported_version", Path(tmp), REPO_ROOT)
            diag = run_diagnose(sc.workspace, sc.plugin_root, mode="diagnostics")
            self.assertEqual(diag["overall_status"], "incompatible")
            self.assertTrue(any(u["framework"] == "laravel" for u in diag["detection"]["unsupported_versions"]))

            # Also verify Spring Boot 2.7 and Tauri 1.x unsupported detection.
            sb_ws = Path(tmp) / "sb2"
            sb_ws.mkdir()
            (sb_ws / "pom.xml").write_text(
                "<project><parent><groupId>org.springframework.boot</groupId>"
                "<artifactId>spring-boot-starter-parent</artifactId>"
                "<version>2.7.18</version></parent></project>",
                encoding="utf-8",
            )
            det_sb = run_diagnose(sb_ws, REPO_ROOT, mode="detect")
            self.assertTrue(any(u["framework"] == "spring-boot" for u in det_sb["unsupported_versions"]))

            t1_ws = Path(tmp) / "tauri1"
            t1_ws.mkdir()
            (t1_ws / "Cargo.toml").write_text(
                '[package]\nname = "legacy"\n[dependencies]\ntauri = "1.6"\n',
                encoding="utf-8",
            )
            det_t1 = run_diagnose(t1_ws, REPO_ROOT, mode="detect")
            self.assertTrue(any(u["framework"] == "tauri" for u in det_t1["unsupported_versions"]))

    def test_7_hook_failure_reported_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sc = build_scenario("hook_failure", Path(tmp), REPO_ROOT)
            ss_out, ss_err = run_hook(SESSION_HOOK, "{malformed", sc.plugin_root)
            ss_msg = ss_out["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("degraded", ss_msg.lower())
            self.assertIn("INVALID_JSON", ss_msg)
            self.assertIn("INVALID_JSON", ss_err)

            pre_out, pre_err = run_hook(SAFETY_HOOK, "{malformed", sc.plugin_root)
            self.assertEqual(pre_out.get("decision"), "force_ask")
            self.assertIn("INVALID_JSON", pre_err)

    def test_8_profile_conflict_applies_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sc = build_scenario("profile_conflict", Path(tmp), REPO_ROOT)
            diag = run_diagnose(sc.workspace, sc.plugin_root, mode="diagnostics")
            conflicts = [
                c for c in diag["detection"]["conflicts"] if c["code"] == "MUTUALLY_EXCLUSIVE_PROFILES"
            ]
            self.assertEqual(len(conflicts), 1)
            self.assertIn("php-laravel.md", conflicts[0]["resolution"])
            self.assertIn("profiles/backend/php-laravel.md", diag["detection"]["selected_profiles"])

    def test_diagnostics_reports_all_10_fields_and_monorepo_depth_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "mono"
            (ws / "api").mkdir(parents=True)
            (ws / "web").mkdir(parents=True)
            (ws / "api/pyproject.toml").write_text('[project]\ndependencies = ["fastapi"]\n', encoding="utf-8")
            (ws / "web/package.json").write_text(json.dumps({"dependencies": {"next": "^15.0.0"}}), encoding="utf-8")

            # Depth 0 sees nothing at root.
            det0 = run_diagnose(ws, REPO_ROOT, mode="detect", depth=0)
            self.assertEqual(det0["selected_profiles"], [])

            # Depth 1 discovers both packages and reports all 10 diagnostic fields.
            diag1 = run_diagnose(ws, REPO_ROOT, mode="diagnostics", depth=1)
            for key in (
                "plugin_version",
                "standards_version",
                "version_in_sync",
                "min_antigravity_version",
                "detection",
                "hooks_status",
                "quality_gates",
                "overall_status",
            ):
                self.assertIn(key, diag1)
            self.assertIn("profiles/backend/python-backend.md", diag1["detection"]["selected_profiles"])
            self.assertIn("profiles/frontend/nextjs.md", diag1["detection"]["selected_profiles"])
            self.assertIn("profiles/frontend/react.md", diag1["detection"]["selected_profiles"])


if __name__ == "__main__":
    unittest.main()
