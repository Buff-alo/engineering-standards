#!/usr/bin/env python3
"""Read-only CLI for plugin diagnostics and deterministic stack detection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_PLUGIN_ROOT = SCRIPT_DIR.parent
HOOKS_DIR = DEFAULT_PLUGIN_ROOT / "hooks"

if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

from _diagnostics import (  # noqa: E402
    collect_diagnostics,
    format_detection_text,
    format_diagnostics_text,
)
from _stack_detector import detect_stack  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect engineering-standards plugin diagnostics or deterministic stack detection."
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path("."),
        help="Target workspace directory (default: .)",
    )
    parser.add_argument(
        "--plugin-root",
        type=Path,
        default=DEFAULT_PLUGIN_ROOT,
        help="Plugin root directory (default: repository root)",
    )
    parser.add_argument(
        "--mode",
        choices=("diagnostics", "detect"),
        default="diagnostics",
        help="Run full diagnostics or stack detection only (default: diagnostics).",
    )
    parser.add_argument(
        "--depth",
        type=int,
        choices=(0, 1),
        default=1,
        help="Directory scan depth: 0=root only, 1=root + top-level dirs (default: 1).",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    args = parser.parse_args(argv)

    if not args.workspace.is_dir():
        print(f"Error: workspace '{args.workspace}' is not an existing directory.", file=sys.stderr)
        return 2
    if not args.plugin_root.is_dir():
        print(f"Error: plugin root '{args.plugin_root}' is not an existing directory.", file=sys.stderr)
        return 2

    if args.mode == "detect":
        report = detect_stack(args.workspace, args.plugin_root, scan_depth=args.depth)
        payload = report.to_dict()
        if args.format == "json":
            print(json.dumps(payload, indent=2))
        else:
            print(format_detection_text(payload))
        return 0

    diag = collect_diagnostics(args.workspace, args.plugin_root, scan_depth=args.depth)
    if args.format == "json":
        print(json.dumps(diag.to_dict(), indent=2))
    else:
        print(format_diagnostics_text(diag))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
