#!/usr/bin/env python3
"""Unit tests for scripts/validate_plugin.py."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import validate_plugin


def build_valid_plugin_fixture(root: Path) -> None:
    (root / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    (root / "core").mkdir()
    for name in ("ENGINEERING.md", "PERSONAS.md", "WORKFLOW.md", "QUALITY-GATES.md"):
        (root / "core" / name).write_text(f"# {name}\n", encoding="utf-8")
    (root / "profiles/backend").mkdir(parents=True)
    (root / "profiles/backend/python-backend.md").write_text("# Python\n", encoding="utf-8")
    (root / "assets").mkdir()
    (root / "assets/logo.svg").write_text("<svg></svg>\n", encoding="utf-8")
    (root / "plugin.json").write_text(
        json.dumps(
            {
                "name": "engineering-standards",
                "displayName": "Engineering Standards",
                "version": "1.0.0",
                "description": "Test plugin.",
                "logo": "assets/logo.svg",
                "suggestedPrompts": ["Detect stack"],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "rules").mkdir()
    (root / "rules/AGENTS.md").write_text(
        "# Anchor\ncore/ENGINEERING.md core/PERSONAS.md core/WORKFLOW.md core/QUALITY-GATES.md\n",
        encoding="utf-8",
    )
    (root / "skills/standards-detect").mkdir(parents=True)
    (root / "skills/standards-detect/SKILL.md").write_text(
        "---\nname: standards-detect\ndescription: >-\n  Detect stack.\n---\nSee [core](../../core/WORKFLOW.md).\n",
        encoding="utf-8",
    )
    (root / "agents").mkdir()
    (root / "agents/standards-backend.md").write_text(
        "---\nname: standards-backend\ndescription: Backend helper.\ntools: Read\n---\nSee `profiles/backend/python-backend.md`.\n",
        encoding="utf-8",
    )
    (root / "hooks").mkdir()
    (root / "hooks/session_start.py").write_text(
        'CORE = ("core/ENGINEERING.md",)\nPROFILE = "profiles/backend/python-backend.md"\n',
        encoding="utf-8",
    )
    (root / "hooks.json").write_text(
        json.dumps(
            {
                "detect": {
                    "SessionStart": [
                        {"type": "command", "command": "python3 ./hooks/session_start.py", "timeout": 5}
                    ]
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )


class ValidatePluginTests(unittest.TestCase):
    def test_valid_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_valid_plugin_fixture(root)
            self.assertEqual(validate_plugin.run_validation(root), [])
            self.assertEqual(validate_plugin.main(["--root", str(root), "--strict"]), 0)

    def test_unknown_field_and_version_mismatch_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_valid_plugin_fixture(root)
            manifest = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
            manifest["version"] = "2.0.0"
            manifest["extraUnknown"] = True
            (root / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
            codes = {f.code for f in validate_plugin.run_validation(root)}
            self.assertIn("UNKNOWN_PLUGIN_FIELD", codes)
            self.assertIn("VERSION_MISMATCH", codes)

    def test_rule_budget_and_frontmatter_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_valid_plugin_fixture(root)
            (root / "rules/AGENTS.md").write_text(
                "---\ntitle: bad\n---\n" + ("x" * 5000),
                encoding="utf-8",
            )
            codes = {f.code for f in validate_plugin.run_validation(root)}
            self.assertIn("RULE_HAS_FRONTMATTER", codes)
            self.assertIn("RULE_EXCEEDS_TARGET_BUDGET", codes)

    def test_broken_hook_script_and_reference_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_valid_plugin_fixture(root)
            (root / "hooks/session_start.py").write_text(
                'BAD = "profiles/backend/nonexistent.md"\n',
                encoding="utf-8",
            )
            (root / "hooks.json").write_text(
                json.dumps(
                    {
                        "detect": {
                            "SessionStart": [
                                {"type": "command", "command": "python3 ./hooks/missing.py", "timeout": 5}
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            codes = {f.code for f in validate_plugin.run_validation(root)}
            self.assertIn("MISSING_HOOK_SCRIPT", codes)
            self.assertIn("BROKEN_HOOK_REFERENCE", codes)

    def test_missing_root_returns_exit_2(self) -> None:
        self.assertEqual(validate_plugin.main(["--root", "/nonexistent/plugin/root"]), 2)


if __name__ == "__main__":
    unittest.main()
