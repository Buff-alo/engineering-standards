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
    for name in ("ENGINEERING.md", "WORKFLOW.md", "QUALITY-GATES.md"):
        (root / "core" / name).write_text(f"# {name}\n", encoding="utf-8")
    (root / "core/PERSONAS.md").write_text(
        "# Personas\n\n## 2. Persona Registry\n\n"
        "| Domain | Primary persona | Responsibilities |\n"
        "|---|---|---|\n"
        "| Python | Senior Backend & Distributed Systems Engineer | APIs |\n",
        encoding="utf-8",
    )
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
                "suggestedPrompts": ["Run diagnostics"],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "compatibility.json").write_text(
        json.dumps(
            {
                "schemaVersion": "1.0",
                "pluginVersion": "1.0.0",
                "standardsVersion": "1.0.0",
                "minAntigravityVersion": "1.3.1",
                "requiredCapabilities": ["rules", "skills", "agents", "hooks.SessionStart"],
                "deprecationPolicy": {"versioning": "semver"},
                "profileCompatibility": {
                    "profiles/backend/python-backend.md": {
                        "id": "backend/python-backend",
                        "persona": "Senior Backend & Distributed Systems Engineer",
                        "companions": [],
                        "status": "supported",
                        "frameworks": {"django": {"minMajor": 4, "maxMajor": 6}},
                    }
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "rules").mkdir()
    (root / "rules/AGENTS.md").write_text(
        "# Anchor\n"
        "core/ENGINEERING.md core/PERSONAS.md core/WORKFLOW.md core/QUALITY-GATES.md\n"
        "- **Skills:** `standards-detect`\n"
        "- **Read-only specialist agents:** `standards-architect`\n",
        encoding="utf-8",
    )
    (root / "skills/standards-detect").mkdir(parents=True)
    (root / "skills/standards-detect/SKILL.md").write_text(
        "---\nname: standards-detect\ndescription: >-\n  Detect stack.\n---\nSee [core](../../core/WORKFLOW.md).\n",
        encoding="utf-8",
    )
    (root / "agents").mkdir()
    (root / "agents/standards-architect.md").write_text(
        "---\n"
        "name: standards-architect\n"
        "description: Read-only architect.\n"
        "tools: Read, Grep, Glob, Bash(git status:*)\n"
        "---\n"
        "## Persona\nx\n"
        "## Scope\nx\n"
        "## Required Standards & Profiles\n`profiles/backend/python-backend.md`\n"
        "## Expected Output Format\nx\n"
        "## File Modification Policy\nx\n"
        "## Non-Overridable Invariants\nx\n"
        "## Uncertainty & Escalation Reporting\nx\n",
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
            compat = json.loads((root / "compatibility.json").read_text(encoding="utf-8"))
            compat["standardsVersion"] = "2.0.0"
            (root / "compatibility.json").write_text(json.dumps(compat), encoding="utf-8")
            codes = {f.code for f in validate_plugin.run_validation(root)}
            self.assertIn("UNKNOWN_PLUGIN_FIELD", codes)
            self.assertIn("VERSION_MISMATCH", codes)
            self.assertIn("COMPAT_VERSION_MISMATCH", codes)

    def test_rule_budget_frontmatter_and_roster_drift_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_valid_plugin_fixture(root)
            (root / "rules/AGENTS.md").write_text(
                "---\ntitle: bad\n---\n"
                "- **Skills:** `standards-other`\n"
                "- **Read-only specialist agents:** `standards-other-agent`\n"
                + ("x" * 5000),
                encoding="utf-8",
            )
            codes = {f.code for f in validate_plugin.run_validation(root)}
            self.assertIn("RULE_HAS_FRONTMATTER", codes)
            self.assertIn("RULE_EXCEEDS_TARGET_BUDGET", codes)
            self.assertIn("RULE_SKILL_ROSTER_MISMATCH", codes)
            self.assertIn("RULE_AGENT_ROSTER_MISMATCH", codes)

    def test_agent_write_tool_and_missing_contract_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_valid_plugin_fixture(root)
            (root / "agents/standards-architect.md").write_text(
                "---\nname: standards-architect\ndescription: bad\ntools: Read, Write, Bash\n---\n## Persona\nx\n",
                encoding="utf-8",
            )
            codes = {f.code for f in validate_plugin.run_validation(root)}
            self.assertIn("AGENT_DISALLOWED_TOOL", codes)
            self.assertIn("AGENT_MISSING_CONTRACT_SECTION", codes)

    def test_broken_hook_script_timeout_and_forbidden_op_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_valid_plugin_fixture(root)
            (root / "hooks/session_start.py").write_text(
                'BAD = "profiles/backend/nonexistent.md"\np.write_text("x")\n',
                encoding="utf-8",
            )
            (root / "hooks.json").write_text(
                json.dumps(
                    {
                        "detect": {
                            "SessionStart": [
                                {"type": "command", "command": "python3 ./hooks/missing.py", "timeout": 30}
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            codes = {f.code for f in validate_plugin.run_validation(root)}
            self.assertIn("MISSING_HOOK_SCRIPT", codes)
            self.assertIn("INVALID_HOOK_TIMEOUT", codes)
            self.assertIn("BROKEN_HOOK_REFERENCE", codes)
            self.assertIn("HOOK_FORBIDDEN_OPERATION", codes)

    def test_compat_stale_and_unregistered_profile_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_valid_plugin_fixture(root)
            (root / "profiles/backend/extra.md").write_text("# Extra\n", encoding="utf-8")
            compat = json.loads((root / "compatibility.json").read_text(encoding="utf-8"))
            compat["profileCompatibility"]["profiles/backend/ghost.md"] = {
                "id": "backend/ghost",
                "persona": "Unknown Persona",
                "companions": ["profiles/backend/missing.md"],
            }
            (root / "compatibility.json").write_text(json.dumps(compat), encoding="utf-8")
            codes = {f.code for f in validate_plugin.run_validation(root)}
            self.assertIn("COMPAT_UNREGISTERED_PROFILE", codes)
            self.assertIn("COMPAT_STALE_PROFILE", codes)
            self.assertIn("COMPAT_UNKNOWN_PERSONA", codes)
            self.assertIn("COMPAT_MISSING_COMPANION", codes)

    def test_missing_root_returns_exit_2(self) -> None:
        self.assertEqual(validate_plugin.main(["--root", "/nonexistent/plugin/root"]), 2)


if __name__ == "__main__":
    unittest.main()
