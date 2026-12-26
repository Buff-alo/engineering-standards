#!/usr/bin/env python3
"""Stop hook: remind once per new dirty git diff state caused by this conversation."""

from __future__ import annotations

import json
from pathlib import Path
import sys

from _git_state import get_git_snapshot_hash, get_state_file, load_state, save_state

REMINDER_REASON = (
    "Uncommitted workspace changes detected. Before finalizing, ensure applicable "
    "verification checks from core/QUALITY-GATES.md have been run (or explicitly state "
    "why they were skipped or blocked) and include a concise completion report "
    "(Implemented, Verification, Limitations, Operational notes)."
)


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

        state_file = get_state_file(payload.get("artifactDirectoryPath"))
        if state_file is None:
            print("{}")
            return 0

        conv_id = str(payload.get("conversationId") or "default")
        state = load_state(state_file)
        entry = state.get(conv_id) or {"baseline": None, "reminded": None, "mutated": None}

        # Skip when this conversation made no workspace edits (avoids false positives
        # from pre-existing diffs, user edits, or concurrent chat sessions).
        if entry.get("mutated") is False:
            print("{}")
            return 0

        current_hash = get_git_snapshot_hash(cwd)
        if not current_hash:
            # Non-git repo (None) or clean working tree ("").
            if entry.get("mutated") is True:
                entry["mutated"] = False
                state[conv_id] = entry
                save_state(state_file, state)
            print("{}")
            return 0

        # Ignore pre-existing uncommitted changes captured at SessionStart.
        if entry.get("baseline") is not None and entry.get("baseline") == current_hash:
            if entry.get("mutated") is True:
                entry["mutated"] = False
                state[conv_id] = entry
                save_state(state_file, state)
            print("{}")
            return 0

        if entry.get("reminded") == current_hash:
            if entry.get("mutated") is True:
                entry["mutated"] = False
                state[conv_id] = entry
                save_state(state_file, state)
            print("{}")
            return 0

        entry["reminded"] = current_hash
        if entry.get("mutated") is True:
            entry["mutated"] = False
        state[conv_id] = entry
        save_state(state_file, state)
        print(json.dumps({"decision": "continue", "reason": REMINDER_REASON}))
        return 0
    except Exception:
        print("{}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
