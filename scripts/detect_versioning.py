#!/usr/bin/env python3
"""CLI wrapper to discover an application's versioning setup, drift, and recommendation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HOOKS_DIR = Path(__file__).resolve().parent.parent / "hooks"
if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

from _versioning import detect_versioning, format_report_text  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Discover an application's versioning scheme, detect drift, and recommend a strategy."
    )
    parser.add_argument("--root", default=".", help="Path to target repository root (default: .)")
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text)",
    )
    parser.add_argument(
        "--fail-on-drift",
        action="store_true",
        help="Exit with code 1 when error-level version drift is detected.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"Error: root directory does not exist: {root}", file=sys.stderr)
        return 1

    report = detect_versioning(root)
    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(format_report_text(report))

    if args.fail_on_drift and any(issue.severity == "error" for issue in report.drift):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
