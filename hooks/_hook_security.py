#!/usr/bin/env python3
"""Shared read-only security primitives for Antigravity plugin hooks and diagnostics."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HOOK_RECURSION_ENV = "ENG_STANDARDS_HOOK_ACTIVE"
MAX_READ_BYTES = 256 * 1024
MAX_STDIN_BYTES = 1024 * 1024
DEFAULT_CMD_TIMEOUT_SECONDS = 2.0

# Explicit read-only binary + subcommand allowlist for hook/inspector subprocesses.
ALLOWED_COMMANDS: frozenset[tuple[str, str]] = frozenset(
    {
        ("git", "tag"),
        ("git", "log"),
    }
)

_CONTROL_CHAR_RE = re.compile(r"[\r\n\t\x00-\x1f\x7f]+")


class SecurityPolicyError(RuntimeError):
    """Raised when a hook attempts a disallowed subprocess or escaping path read."""


@dataclass(frozen=True)
class CommandResult:
    """Structured result for an allowlisted read-only subprocess execution."""

    ok: bool
    stdout: str
    returncode: int | None
    error_code: str | None = None  # None | "MISSING_DEPENDENCY" | "TIMEOUT" | "NONZERO_EXIT" | "OS_ERROR"


def sanitize_diagnostic(text: str, max_len: int = 240) -> str:
    """Strip control characters and bound length for safe stderr/notice output."""
    cleaned = _CONTROL_CHAR_RE.sub(" ", text).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


def is_recursive_invocation() -> bool:
    """Return True if already executing inside an engineering-standards hook."""
    return os.environ.get(HOOK_RECURSION_ENV) == "1"


def emit_stderr_diagnostic(hook_name: str, level: str, code: str, message: str) -> None:
    """Write a single sanitized diagnostic line to stderr."""
    safe_hook = sanitize_diagnostic(hook_name, 64)
    safe_level = sanitize_diagnostic(level, 16).upper()
    safe_code = sanitize_diagnostic(code, 64).upper()
    safe_msg = sanitize_diagnostic(message, 240)
    print(f"[{safe_hook}] {safe_level} {safe_code}: {safe_msg}", file=sys.stderr)


def read_bounded_stdin(max_bytes: int = MAX_STDIN_BYTES) -> tuple[str | None, str | None]:
    """Read hook stdin up to max_bytes, returning (text, error_code)."""
    try:
        raw = sys.stdin.buffer.read(max_bytes + 1)
    except OSError:
        return None, "STDIN_READ_ERROR"
    if len(raw) > max_bytes:
        return None, "STDIN_TOO_LARGE"
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "STDIN_INVALID_UTF8"


def safe_resolve_contained(root: Path, rel_path: str) -> Path | None:
    """Resolve rel_path strictly inside root, rejecting path traversal or escaping symlinks."""
    if not rel_path or rel_path.startswith("/") or "\x00" in rel_path:
        return None
    try:
        resolved_root = root.resolve()
        candidate = (root / rel_path).resolve()
        if not candidate.is_relative_to(resolved_root):
            return None
        return candidate
    except OSError:
        return None


def safe_exists(root: Path, rel_path: str) -> bool:
    """Return True if rel_path exists and resolves inside root."""
    candidate = safe_resolve_contained(root, rel_path)
    if candidate is None:
        return False
    try:
        return candidate.exists()
    except OSError:
        return False


def safe_is_file(root: Path, rel_path: str) -> bool:
    """Return True if rel_path is a regular file resolving inside root."""
    candidate = safe_resolve_contained(root, rel_path)
    if candidate is None:
        return False
    try:
        return candidate.is_file()
    except OSError:
        return False


def safe_read_text(
    root: Path,
    rel_path: str,
    max_bytes: int = MAX_READ_BYTES,
) -> tuple[str | None, str | None]:
    """Read a root-contained UTF-8 file up to max_bytes.

    Returns ``(text, error_code)`` where ``error_code`` is one of:
    ``None``, ``"MISSING"``, ``"PATH_ESCAPE"``, ``"OVERSIZED"``, or ``"OS_ERROR"``.
    """
    try:
        resolved_root = root.resolve()
        raw_target = root / rel_path
        if rel_path.startswith("/") or "\x00" in rel_path:
            return None, "PATH_ESCAPE"
        candidate = raw_target.resolve()
        if not candidate.is_relative_to(resolved_root):
            return None, "PATH_ESCAPE"
        if not candidate.is_file():
            return None, "MISSING"
        with candidate.open("rb") as fh:
            data = fh.read(max_bytes + 1)
        if len(data) > max_bytes:
            return None, "OVERSIZED"
        return data.decode("utf-8", errors="ignore"), None
    except OSError:
        return None, "OS_ERROR"


def safe_read_json(
    root: Path,
    rel_path: str,
    max_bytes: int = MAX_READ_BYTES,
) -> tuple[dict | None, str | None]:
    """Read and parse a root-contained JSON object file safely."""
    text, err = safe_read_text(root, rel_path, max_bytes=max_bytes)
    if err is not None or text is None:
        return None, err
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None, "INVALID_JSON"
    if not isinstance(parsed, dict):
        return None, "INVALID_JSON_TYPE"
    return parsed, None


def run_allowed_command(
    binary: str,
    args: list[str],
    cwd: Path,
    timeout: float = DEFAULT_CMD_TIMEOUT_SECONDS,
) -> CommandResult:
    """Execute an explicitly allowlisted read-only command with shell=False and recursion guard."""
    if not isinstance(args, list) or not args:
        raise SecurityPolicyError("Allowlisted command requires an explicit subcommand.")
    subcommand = args[0]
    if (binary, subcommand) not in ALLOWED_COMMANDS:
        raise SecurityPolicyError(f"Disallowed command: ({binary!r}, {subcommand!r}).")
    if timeout <= 0 or timeout > 5.0:
        raise SecurityPolicyError("Command timeout must be within (0, 5.0] seconds.")

    env = os.environ.copy()
    env[HOOK_RECURSION_ENV] = "1"
    env.setdefault("GIT_OPTIONAL_LOCKS", "0")

    try:
        proc = subprocess.run(
            [binary, *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            env=env,
            check=False,
        )
    except FileNotFoundError:
        return CommandResult(ok=False, stdout="", returncode=None, error_code="MISSING_DEPENDENCY")
    except subprocess.TimeoutExpired:
        return CommandResult(ok=False, stdout="", returncode=None, error_code="TIMEOUT")
    except OSError:
        return CommandResult(ok=False, stdout="", returncode=None, error_code="OS_ERROR")

    if proc.returncode != 0:
        return CommandResult(ok=False, stdout="", returncode=proc.returncode, error_code="NONZERO_EXIT")
    return CommandResult(ok=True, stdout=proc.stdout.strip(), returncode=0, error_code=None)
