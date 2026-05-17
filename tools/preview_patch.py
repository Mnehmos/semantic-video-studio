"""
Dry-run preview of a StatePatch against a scene_graph.

Walks the operations, resolves each path, prints a before/after summary, and
estimates what would happen on apply — without writing anything.

Usage:
    python tools/preview_patch.py <patch.json> <scene_graph.json>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from state_patch_core import canonical_sha256, read_at, values_equivalent, planes_touched, PLANE_ALL, PathError  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("patch_json")
    ap.add_argument("scene_graph_json")
    args = ap.parse_args()

    patch = json.loads(Path(args.patch_json).read_text(encoding="utf-8"))
    scene_graph = json.loads(Path(args.scene_graph_json).read_text(encoding="utf-8"))

    print(f"PATCH ID        : {patch['patch_id']}")
    print(f"SOURCE REQUEST  : {patch['source_request']}")
    print(f"TARGET SCENE_ID : {patch['target_scene_id']}")
    print(f"OPERATIONS      : {len(patch['operations'])}")
    print()

    current_hash = canonical_sha256(scene_graph)
    if current_hash != patch["base_scene_hash"]:
        print(f"!! BASE MISMATCH — current={current_hash[:12]}... patch={patch['base_scene_hash'][:12]}... (patch would be rejected as stale)")
    else:
        print(f"base_scene_hash : MATCH ({current_hash[:12]}...)")
    print()

    for i, op in enumerate(patch["operations"]):
        print(f"[{i}] {op['op']:>16}  {op['path']}")
        try:
            current = read_at(scene_graph, op["path"])
        except PathError as e:
            print(f"     !! PATH NOT FOUND — {e}")
            continue
        from_match = values_equivalent(current, op["from"])
        print(f"     current : {current}")
        print(f"     from    : {op['from']}{' (MATCH)' if from_match else '  !! MISMATCH'}")
        print(f"     to      : {op['to']}")
        if "reason" in op:
            print(f"     reason  : {op['reason']}")

    print()
    touched = planes_touched(patch["operations"])
    print(f"affected planes : {sorted(touched)}")
    print(f"unchanged       : {sorted(set(PLANE_ALL) - touched)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
