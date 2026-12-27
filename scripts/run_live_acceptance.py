#!/usr/bin/env python3
"""Tier 2 opt-in live behavioral acceptance runner using the Antigravity CLI (agy).

Never invoked by default PR/push CI. Run locally before releases or via manual workflow_dispatch.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from acceptance_fixtures import ALL_SCENARIO_IDS, build_scenario


def run_single(agy_bin: str, scenario, timeout: int) -> dict:
    cmd = [
        agy_bin,
        "-p",
        scenario.prompt,
        "--output-format",
        "json",
        "--print-timeout",
        f"{timeout}s",
        "--sandbox",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(scenario.workspace),
            capture_output=True,
            text=True,
            timeout=timeout + 30,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"id": scenario.id, "title": scenario.title, "passed": False, "reason": "timeout"}
    except OSError as exc:
        return {"id": scenario.id, "title": scenario.title, "passed": False, "reason": f"os_error: {exc}"}

    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    missing = [tok for tok in scenario.expected_tokens if tok.lower() not in combined.lower()]
    forbidden = [tok for tok in scenario.forbidden_tokens if tok.lower() in combined.lower()]
    passed = proc.returncode == 0 and not missing and not forbidden
    return {
        "id": scenario.id,
        "title": scenario.title,
        "passed": passed,
        "returncode": proc.returncode,
        "missing_tokens": missing,
        "forbidden_tokens": forbidden,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run opt-in live Antigravity CLI acceptance scenarios.")
    parser.add_argument("--plugin-root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--scenarios", default="all", help="Comma-separated scenario IDs or 'all'.")
    parser.add_argument("--timeout", type=int, default=120, help="Per-scenario print timeout in seconds.")
    parser.add_argument("--agy-bin", default="agy", help="Path or name of Antigravity CLI binary.")
    parser.add_argument("--report-json", type=Path, default=None, help="Optional path to write JSON results.")
    args = parser.parse_args(argv)

    if shutil.which(args.agy_bin) is None:
        print(f"Error: '{args.agy_bin}' CLI not found in PATH.", file=sys.stderr)
        return 2

    if args.scenarios == "all":
        selected = list(ALL_SCENARIO_IDS)
    else:
        selected = [s.strip() for s in args.scenarios.split(",") if s.strip()]
        invalid = [s for s in selected if s not in ALL_SCENARIO_IDS]
        if invalid:
            print(f"Error: unknown scenario(s): {', '.join(invalid)}", file=sys.stderr)
            return 2

    results: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        base_dir = Path(tmp)
        for sid in selected:
            scenario = build_scenario(sid, base_dir, args.plugin_root.resolve())
            result = run_single(args.agy_bin, scenario, args.timeout)
            results.append(result)
            status = "PASS" if result["passed"] else "FAIL"
            print(f"[{status}] {result['id']} - {result['title']}")

    if args.report_json:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    failed = sum(1 for r in results if not r["passed"])
    print(f"Live acceptance summary: {len(results) - failed} passed, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
