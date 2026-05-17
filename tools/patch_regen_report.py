"""
Emit the partial-regeneration report for a StatePatch.

Pure heuristic over op paths: maps each path to one of {scene_graph,
asset_manifest, timeline, render_plan} and reports affected vs unchanged
planes. Downstream, the orchestrator decides which build steps to re-run.

Usage:
    python tools/patch_regen_report.py <patch.json> [--out <report.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from state_patch_core import planes_touched, PLANE_ALL  # noqa: E402


def build_report(patch: dict) -> dict:
    touched = planes_touched(patch["operations"])
    return {
        "patch_id": patch["patch_id"],
        "affected_planes": sorted(touched),
        "unchanged_planes": sorted(set(PLANE_ALL) - touched),
        "requires_rerender": True,
        "requires_asset_regen": "asset_manifest" in touched,
        "requires_timeline_regen": "timeline" in touched,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("patch_json")
    ap.add_argument("--out", help="Write the report JSON to this path (default: stdout only)")
    args = ap.parse_args()

    patch = json.loads(Path(args.patch_json).read_text(encoding="utf-8"))
    report = build_report(patch)

    print(json.dumps(report, indent=2))
    if args.out:
        out = Path(args.out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"[regen-report] -> {out.relative_to(REPO_ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
