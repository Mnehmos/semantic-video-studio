"""
Aggregate shot-grammar usage across the prompt suite.

Loads every shot_plan in outputs/manifests/ and reports:
  - per shot type: counts and example scene ids
  - scenes missing shot plans
  - scenes whose plan has no targets

Usage:
    python tools/shot_grammar_report.py [--out <report.json>]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_DIR = REPO_ROOT / "outputs" / "manifests"


def build_report() -> dict:
    plans = []
    for p in MANIFEST_DIR.glob("shot_plan_state_pack_*.json"):
        plans.append(json.loads(p.read_text(encoding="utf-8")))

    by_type: Counter[str] = Counter()
    scenes_with_type: dict[str, list[str]] = defaultdict(list)
    no_target_shots: list[dict] = []

    for plan in plans:
        for s in plan["shots"]:
            t = s["type"]
            by_type[t] += 1
            scenes_with_type[t].append(plan["scene_id"])
            targets = [s.get("target_object_id")] if s.get("target_object_id") else s.get("target_object_ids", [])
            targets = [x for x in targets if x]
            if not targets:
                no_target_shots.append({"shot_plan_id": plan["shot_plan_id"], "shot_id": s["shot_id"]})

    return {
        "total_plans": len(plans),
        "total_shots": sum(by_type.values()),
        "by_shot_type": dict(by_type),
        "scenes_by_shot_type": {k: sorted(set(v)) for k, v in scenes_with_type.items()},
        "no_target_shots": no_target_shots,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(MANIFEST_DIR / "shot_grammar_report.json"))
    args = ap.parse_args()
    r = build_report()
    p = Path(args.out).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(r, indent=2) + "\n", encoding="utf-8")
    print(f"[shot-grammar] plans={r['total_plans']} shots={r['total_shots']} by_type={r['by_shot_type']}")
    print(f"[shot-grammar] -> {p.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
