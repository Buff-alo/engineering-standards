#!/usr/bin/env python3
"""Stop hook: remind once per dirty git diff state to verify and report honestly."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

MAX_STATE_ENTRIES = 200
IGNORED_SUFFIXES = (".DS_Store", ".tmp", ".log")
REMINDER_REASON = (
    "Uncommitted workspace changes detected. Before finalizing, ensure applicable "
    "verification checks from core/QUALITY-GATES.md have been run (or explicitly state "
    "why they were skipped or blocked) and include a concise completion report "
    "(Implemented, Verification, Limitations, Operational notes)."
)


def get_dirty_porcelain(cwd: Path) -> list[str] | None:
    """Return filtered `git status --porcelain` lines, or None if not a git repo."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None

    lines: list[str] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        path_part = line[3:].strip().strip('"')
        if path_part.endswith(IGNORED_SUFFIXES):
            continue
        lines.append(line)
    return lines


def load_state(state_file: Path) -> dict[str, str]:
    """Load persisted conversationId -> diff hash map safely."""
    try:
        if not state_file.is_file():
            return {}
        data = json.loads(state_file.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_state(state_file: Path, state: dict[str, str]) -> None:
    """Atomically write bounded state dictionary."""
    trimmed = dict(list(state.items())[-MAX_STATE_ENTRIES:])
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_file.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(trimmed, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, state_file)


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            print("{}")
            return 0

        if payload.get("continuationActive") is True:
            print("{}")
            return 0
        if payload.get("terminationReason") != "NO_TOOL_CALL":
            print("{}")
            return 0
        if payload.get("error"):
            print("{}")
            return 0

        cwd_raw = payload.get("cwd")
        if not isinstance(cwd_raw, str) or not cwd_raw.strip():
            print("{}")
            return 0
        cwd = Path(cwd_raw)
        if not cwd.is_dir():
            print("{}")
            return 0

        dirty_lines = get_dirty_porcelain(cwd)
        if not dirty_lines:
            print("{}")
            return 0

        dirty_hash = hashlib.sha256("\n".join(dirty_lines).encode("utf-8")).hexdigest()
        conv_id = str(payload.get("conversationId") or "default")
        artifact_dir_raw = payload.get("artifactDirectoryPath")
        if not isinstance(artifact_dir_raw, str) or not artifact_dir_raw.strip():
            print("{}")
            return 0

        state_file = Path(artifact_dir_raw) / "scratch" / ".standards_stop_state.json"
        state = load_state(state_file)
        if state.get(conv_id) == dirty_hash:
            print("{}")
            return 0

        state[conv_id] = dirty_hash
        save_state(state_file, state)
        print(json.dumps({"decision": "continue", "reason": REMINDER_REASON}))
        return 0
    except Exception:
        print("{}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
