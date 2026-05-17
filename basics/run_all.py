"""
SVS basics gate.

One command, runs every test, writes a structured JSON report and a
human-readable Markdown report, logs a `basics_gate_run` provenance event,
exits 0 on pass / nonzero on fail.

Usage:
    python basics/run_all.py
    python basics/run_all.py --fast
    python basics/run_all.py --offline
    python basics/run_all.py --require-mcp
"""

from __future__ import annotations

import argparse
import importlib
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _common import REPO_ROOT, TOOLS_DIR  # noqa: E402
from report import write_reports  # noqa: E402

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from mcp_event_log import log_event  # noqa: E402

TESTS = [
    "test_00_environment",
    "test_01_state_render",
    "test_02_plane_regen",
    "test_03_mcp_roundtrip",
    "test_04_semantic_patch",
    "test_05_prompt_to_state",
    "test_06_negative_fixtures",
]

DISPLAY = {
    "test_00_environment":      "Environment",
    "test_01_state_render":     "State render",
    "test_02_plane_regen":      "Plane regen",
    "test_03_mcp_roundtrip":    "MCP round-trip",
    "test_04_semantic_patch":   "Semantic patch",
    "test_05_prompt_to_state":  "Prompt-to-state",
    "test_06_negative_fixtures":"Negative fixtures",
}


def _badge(status: str) -> str:
    return {"pass": "[PASS]", "fail": "[FAIL]", "skip": "[SKIP]"}.get(status, f"[{status.upper()}]")


def main() -> int:
    ap = argparse.ArgumentParser(description="SVS basics gate — invariant suite for the core loop.")
    ap.add_argument("--fast", action="store_true", help="Skip expensive renders; rely on prior render manifests.")
    ap.add_argument("--offline", action="store_true", help="Skip anything that needs network or large external tools.")
    ap.add_argument("--require-mcp", action="store_true", help="Fail the MCP round-trip test if the addon socket isn't reachable.")
    args = ap.parse_args()

    opts = {"fast": args.fast, "offline": args.offline, "require_mcp": args.require_mcp}

    started_t = time.time()
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started_t))

    print("SVS BASICS GATE")
    print()

    results: list[dict] = []
    for mod_name in TESTS:
        try:
            mod = importlib.import_module(mod_name)
            r = mod.run(opts)
        except Exception:
            r = {
                "name": DISPLAY.get(mod_name, mod_name),
                "status": "fail",
                "assertions": 0,
                "artifacts": [],
                "failure_reason": f"unhandled exception in {mod_name}: {traceback.format_exc().splitlines()[-1]}",
                "skipped_reason": None,
                "notes": [],
                "duration_seconds": 0.0,
            }
        display_name = DISPLAY.get(mod_name, r.get("name", mod_name))
        r["name"] = display_name
        results.append(r)
        print(f"{_badge(r['status'])} {display_name}")
        for note in r.get("notes", []):
            print(f"        {note}")
        if r["status"] == "fail":
            print(f"        Failure: {r['failure_reason']}")
        elif r["status"] == "skip":
            print(f"        Skipped: {r['skipped_reason']}")

    ended_t = time.time()
    ended_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ended_t))
    duration = ended_t - started_t

    any_fail = any(r["status"] == "fail" for r in results)
    suite_status = "fail" if any_fail else "pass"

    json_path, md_path = write_reports(results, started_at, ended_at, duration, opts, suite_status)
    failure_summary = [{"test": r["name"], "reason": r["failure_reason"]} for r in results if r["status"] == "fail"]

    log_event(
        "basics_gate_run",
        suite="svs_basics",
        status=suite_status,
        tests_run=len(results),
        failures=len(failure_summary),
        failure_summary=failure_summary,
        duration_seconds=round(duration, 3),
        opts=opts,
    )

    print()
    print(f"Result: {suite_status.upper()}")
    if any_fail:
        for f in failure_summary:
            print(f"Failed test: {f['test']}")
            print(f"Reason: {f['reason']}")
    print()
    print(f"Reports: {json_path.relative_to(REPO_ROOT)}  |  {md_path.relative_to(REPO_ROOT)}")

    return 1 if any_fail else 0


if __name__ == "__main__":
    sys.exit(main())
