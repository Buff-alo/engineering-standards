#!/usr/bin/env python3
"""PreToolUse hook: prompt with force_ask for high-risk shell commands."""

from __future__ import annotations

import json
import re
import sys

# Each entry is (compiled_regex, static_categorical_reason).
# Reasons MUST NEVER echo the command line or matched secret values.
HIGH_RISK_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\bgit\b[^\n|;&]*\bpush\b[^\n|;&]*(?:--force\b(?!-with-lease)|(?<=\s)-f\b)"),
        "Destructive git push (--force / -f) can overwrite shared remote history. Confirm before running.",
    ),
    (
        re.compile(r"\bgit\b[^\n|;&]*\breset\b[^\n|;&]*--hard\b"),
        "Destructive git reset --hard permanently discards uncommitted changes. Confirm before running.",
    ),
    (
        re.compile(
            r"\bgit\b[^\n|;&]*\bclean\b[^\n|;&]*(?:-[a-zA-Z]*f[a-zA-Z]*d|-[a-zA-Z]*d[a-zA-Z]*f|(?:--force|-f)\b[^\n|;&]*-d\b|-d\b[^\n|;&]*(?:--force|-f)\b)"
        ),
        "Destructive git clean removes untracked files and directories permanently. Confirm before running.",
    ),
    (
        re.compile(r"\bgit\b[^\n|;&]*--no-verify\b"),
        "Skipping git verification hooks (--no-verify) bypasses repository safety checks. Confirm before running.",
    ),
    (
        re.compile(
            r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:sh|bash|zsh|dash|python3?|node)\b"
        ),
        "Piping remote content directly into an interpreter is a supply-chain risk. Confirm before running.",
    ),
    (
        re.compile(
            r"\brm\b[^\n|;&]*(?:-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*|-[a-zA-Z]*f[a-zA-Z]*r[a-zA-Z]*|--recursive\b[^\n|;&]*--force\b|--force\b[^\n|;&]*--recursive\b|-r\b[^\n|;&]*-f\b|-f\b[^\n|;&]*-r\b)[^\n|;&]*\s+(?:/|/\*|~|~/\*|\$HOME|\$\{HOME\}|\.{1,2}/?|\*)(?=\s|$|[;|&])"
        ),
        "Recursive force deletion targeting a broad or root-relative path is high risk. Confirm before running.",
    ),
    (
        re.compile(
            r"\b(?:cat|head|tail|less|more|sed|awk|grep|bat|strings|base64|xxd|type)\b[^\n|;&]*(?:(?:^|[\s/\"'])\.env(?!\.(?:example|sample|template|dist)\b)(?:\.[A-Za-z0-9_-]+)?(?=$|[\s/\"'|;&])|\b(?:id_rsa|id_ed25519|id_ecdsa|credentials\.json|\.aws/credentials|\.npmrc|\.netrc)\b|[^\s\"']+\.(?:pem|key)\b)"
        ),
        "Command appears to read a potential secret or private key file. Confirm to avoid exposing credentials.",
    ),
)


def classify_command(command_line: str) -> str | None:
    """Return a categorical warning reason if command_line matches a high-risk rule."""
    for pattern, reason in HIGH_RISK_RULES:
        if pattern.search(command_line):
            return reason
    return None


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            print("{}")
            return 0

        tool_call = payload.get("toolCall")
        if not isinstance(tool_call, dict) or tool_call.get("name") != "run_command":
            print("{}")
            return 0

        args = tool_call.get("args")
        if not isinstance(args, dict):
            print("{}")
            return 0

        command_line = args.get("CommandLine")
        if not isinstance(command_line, str) or not command_line.strip():
            print("{}")
            return 0

        reason = classify_command(command_line)
        if reason is None:
            print("{}")
            return 0

        print(json.dumps({"decision": "force_ask", "reason": reason}))
        return 0
    except Exception:
        print("{}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
