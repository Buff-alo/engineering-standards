#!/usr/bin/env python3
"""Shared git snapshot and session baseline state helpers for lifecycle hooks."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

MAX_STATE_ENTRIES = 200
MAX_UNTRACKED_HASH_BYTES = 1024 * 1024
IGNORED_SUFFIXES = (".DS_Store", ".tmp", ".log")
STATE_REL_PATH = Path("scratch") / ".standards_stop_state.json"


def _run_git(cwd: Path, args: list[str]) -> subprocess.CompletedProcess[bytes] | None:
    """Run a git command with a tight timeout and return None on failure."""
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _is_ignored(path_str: str) -> bool:
    return path_str.endswith(IGNORED_SUFFIXES)


def _hash_untracked_file(cwd: Path, rel_path: str) -> bytes:
    """Return a bounded content/stat digest for an untracked file."""
    target = cwd / rel_path
    try:
        resolved_ws = cwd.resolve()
        resolved_target = target.resolve()
        if not resolved_target.is_relative_to(resolved_ws):
            return b"OUTSIDE"
        st = target.lstat()
        if target.is_symlink():
            return b"SYMLINK:" + os.readlink(target).encode("utf-8", errors="replace")
        if not target.is_file():
            return f"NONFILE:{st.st_mode}:{st.st_size}".encode("utf-8")
        if st.st_size > MAX_UNTRACKED_HASH_BYTES:
            return f"LARGE:{st.st_size}:{st.st_mtime_ns}".encode("utf-8")
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        return f"FILE:{st.st_size}:{digest}".encode("utf-8")
    except OSError:
        return b"MISSING"


def get_git_snapshot_hash(cwd: Path) -> str | None:
    """Return a content-aware SHA-256 of the dirty workspace state.

    Returns:
        - ``None`` if ``cwd`` is not a git repository or git fails.
        - ``""`` if the working tree has no non-ignored changes.
        - A SHA-256 hex digest covering porcelain status, tracked diffs, and
          untracked file digests when dirty.
    """
    proc = _run_git(cwd, ["status", "--porcelain", "-z", "--untracked-files=all"])
    if proc is None or proc.returncode != 0:
        return None

    raw_entries = proc.stdout.split(b"\0")
    entries: list[tuple[str, str]] = []
    idx = 0
    while idx < len(raw_entries):
        item = raw_entries[idx]
        idx += 1
        if not item:
            continue
        decoded = item.decode("utf-8", errors="surrogateescape")
        if len(decoded) < 4:
            continue
        status = decoded[:2]
        path_part = decoded[3:]
        # Rename/copy entries are followed by the source path in -z output.
        if ("R" in status or "C" in status) and idx < len(raw_entries):
            orig = raw_entries[idx].decode("utf-8", errors="surrogateescape")
            idx += 1
            if _is_ignored(path_part) and _is_ignored(orig):
                continue
            entries.append((status, f"{orig}->{path_part}"))
            continue
        if _is_ignored(path_part):
            continue
        entries.append((status, path_part))

    if not entries:
        return ""

    entries.sort()
    hasher = hashlib.sha256()
    for status, path_part in entries:
        hasher.update(status.encode("utf-8", errors="replace"))
        hasher.update(b"\t")
        hasher.update(path_part.encode("utf-8", errors="replace"))
        hasher.update(b"\0")

    # Include tracked diff contents so edits to already-dirty files change the hash.
    diff_head = _run_git(cwd, ["diff", "--no-color", "--binary", "HEAD"])
    if diff_head is not None and diff_head.returncode == 0:
        hasher.update(b"DIFF_HEAD\0")
        hasher.update(diff_head.stdout)
    else:
        # Unborn HEAD (no commits yet): hash staged + unstaged diffs separately.
        diff_unstaged = _run_git(cwd, ["diff", "--no-color", "--binary"])
        if diff_unstaged is not None and diff_unstaged.returncode == 0:
            hasher.update(b"DIFF_UNSTAGED\0")
            hasher.update(diff_unstaged.stdout)
        diff_staged = _run_git(cwd, ["diff", "--cached", "--no-color", "--binary"])
        if diff_staged is not None and diff_staged.returncode == 0:
            hasher.update(b"DIFF_STAGED\0")
            hasher.update(diff_staged.stdout)

    for status, path_part in entries:
        if status == "??":
            hasher.update(b"UNTRACKED\0")
            hasher.update(path_part.encode("utf-8", errors="replace"))
            hasher.update(b"\0")
            hasher.update(_hash_untracked_file(cwd, path_part))
            hasher.update(b"\0")

    return hasher.hexdigest()


def get_state_file(artifact_dir_raw: object) -> Path | None:
    """Resolve the per-artifact state file path safely."""
    if not isinstance(artifact_dir_raw, str) or not artifact_dir_raw.strip():
        return None
    return Path(artifact_dir_raw) / STATE_REL_PATH


def load_state(state_file: Path) -> dict[str, dict[str, str | bool | None]]:
    """Load persisted conversationId -> {baseline, reminded, mutated} map safely."""
    try:
        if not state_file.is_file():
            return {}
        data = json.loads(state_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        result: dict[str, dict[str, str | bool | None]] = {}
        for key, value in data.items():
            conv_id = str(key)
            if isinstance(value, str):
                # Backward compatibility with legacy {conv_id: reminded_hash}.
                result[conv_id] = {"baseline": None, "reminded": value, "mutated": None}
            elif isinstance(value, dict):
                baseline = value.get("baseline")
                reminded = value.get("reminded")
                mutated = value.get("mutated")
                result[conv_id] = {
                    "baseline": baseline if isinstance(baseline, str) else None,
                    "reminded": reminded if isinstance(reminded, str) else None,
                    "mutated": mutated if isinstance(mutated, bool) else None,
                }
        return result
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state_file: Path, state: dict[str, dict[str, str | bool | None]]) -> None:
    """Atomically write bounded state dictionary."""
    trimmed = dict(list(state.items())[-MAX_STATE_ENTRIES:])
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_file.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(trimmed, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, state_file)
