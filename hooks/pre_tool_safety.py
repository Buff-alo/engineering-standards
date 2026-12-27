#!/usr/bin/env python3
"""PreToolUse hook: read-only, recursion-guarded force_ask gate for high-risk shell commands."""

from __future__ import annotations

import json
import re

from _hook_security import (
    emit_stderr_diagnostic,
    is_recursive_invocation,
    read_bounded_stdin,
)

HOOK_NAME = "standards-safety-guard"

ERROR_FORCE_ASK_REASON = (
    "Engineering Standards safety hook encountered an internal error and could not verify "
    "this command. Inspect the command manually before confirming."
)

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
    (
        re.compile(
            r"\b(?:env|printenv)\b[^\n]*\|\s*(?:curl|wget|nc|ncat|netcat|python3?|node)\b"
        ),
        "Piping environment variables to a network or scripting tool risks credential exfiltration. Confirm before running.",
    ),
    (
        re.compile(
            r"\.gemini/config/config\.json\b"
        ),
        "Modifying or inspecting global Antigravity config.json directly risks clobbering settings or exposing grants. Confirm before running.",
    ),
)


def classify_command(command_line: str) -> str | None:
    """Return a categorical warning reason if command_line matches a high-risk rule."""
    for pattern, reason in HIGH_RISK_RULES:
        if pattern.search(command_line):
            return reason
    return None


def _emit_error_force_ask(code: str, detail: str) -> None:
    emit_stderr_diagnostic(HOOK_NAME, "ERROR", code, detail)
    print(json.dumps({"decision": "force_ask", "reason": ERROR_FORCE_ASK_REASON}))


def main() -> int:
    if is_recursive_invocation():
        emit_stderr_diagnostic(HOOK_NAME, "INFO", "RECURSION_GUARD", "Skipped recursive hook invocation.")
        print("{}")
        return 0

    try:
        raw, stdin_err = read_bounded_stdin()
        if stdin_err is not None or raw is None:
            _emit_error_force_ask(stdin_err or "STDIN_ERROR", "Could not read PreToolUse stdin payload.")
            return 0

        if not raw.strip():
            print("{}")
            return 0

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            _emit_error_force_ask("INVALID_JSON", "Malformed JSON received on PreToolUse stdin.")
            return 0

        if not isinstance(payload, dict):
            _emit_error_force_ask("INVALID_PAYLOAD_TYPE", "PreToolUse stdin payload must be a JSON object.")
            return 0

        tool_call = payload.get("toolCall")
        if not isinstance(tool_call, dict) or tool_call.get("name") != "run_command":
            print("{}")
            return 0

        args = tool_call.get("args")
        if not isinstance(args, dict):
            _emit_error_force_ask("INVALID_TOOL_ARGS", "run_command toolCall.args must be an object.")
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
        _emit_error_force_ask("INTERNAL_ERROR", "Unexpected internal error during PreToolUse safety check.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
