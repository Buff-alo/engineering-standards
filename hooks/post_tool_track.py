#!/usr/bin/env python3
"""PostToolUse hook: mark current conversation as having mutated workspace files."""

from __future__ import annotations

import json
from pathlib import Path
import sys

from _git_state import get_state_file, load_state, save_state

MUTATING_TOOLS = frozenset({"edit_file", "write_file"})
PATH_ARG_KEYS = ("Path", "path", "TargetFile", "target_file")


def _target_in_workspace(args: dict, cwd: Path) -> bool:
    """Return True if the edited path is inside cwd (or cannot be determined)."""
    target_raw: str | None = None
    for key in PATH_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            target_raw = val.strip()
            break
    if target_raw is None:
        return True
    try:
        resolved_cwd = cwd.resolve()
        candidate = Path(target_raw)
        if not candidate.is_absolute():
            candidate = cwd / candidate
        return candidate.resolve().is_relative_to(resolved_cwd)
    except OSError:
        return False


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            print("{}")
            return 0

        if payload.get("error"):
            print("{}")
            return 0

        tool_call = payload.get("toolCall")
        if not isinstance(tool_call, dict) or tool_call.get("name") not in MUTATING_TOOLS:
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

        args = tool_call.get("args")
        if not isinstance(args, dict):
            args = {}
        if not _target_in_workspace(args, cwd):
            print("{}")
            return 0

        state_file = get_state_file(payload.get("artifactDirectoryPath"))
        if state_file is None:
            print("{}")
            return 0

        conv_id = str(payload.get("conversationId") or "default")
        state = load_state(state_file)
        entry = state.get(conv_id) or {"baseline": None, "reminded": None, "mutated": False}
        if entry.get("mutated") is not True:
            entry["mutated"] = True
            state[conv_id] = entry
            save_state(state_file, state)

        print("{}")
        return 0
    except Exception:
        print("{}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
