"""
Emit the prompt-compile regeneration report.

For a fresh prompt compile, all four planes are created from scratch, so
created_planes == affected_planes == {scene_graph, asset_manifest, timeline,
render_plan}, and every downstream regen flag is true (render, asset
synthesis, timeline bake).

Usage:
    python tools/prompt_regen_report.py <state_pack.json> [--out <report.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def build_report(state_pack: dict) -> dict:
    planes = list(state_pack["created_planes"])
    return {
        "source": "prompt_compile",
        "state_pack_id": state_pack["state_pack_id"],
        "created_planes": planes,
        "affected_planes": planes,
        "requires_rerender": True,
        "requires_asset_regen": "asset_manifest" in planes,
        "requires_timeline_regen": "timeline" in planes,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("state_pack_json")
    ap.add_argument("--out")
    args = ap.parse_args()

    state_pack = json.loads(Path(args.state_pack_json).read_text(encoding="utf-8"))
    report = build_report(state_pack)
    print(json.dumps(report, indent=2))
    if args.out:
        out = Path(args.out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"[regen-report] -> {out.relative_to(REPO_ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
