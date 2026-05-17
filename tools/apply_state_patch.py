"""
Apply a validated StatePatch — fork only, never overwrite the original.

Writes:
  - examples/<variant_dir>/scene_graph.json   (patched copy)
  - examples/<variant_dir>/timeline.json      (byte-copy from base example)
  - examples/<variant_dir>/asset_manifest.json (byte-copy)
  - examples/<variant_dir>/render_plan.json   (new render_id + output path so build_video.py can render it independently)
  - outputs/manifests/<patch_id>.result.json  (PatchResult)
  - outputs/logs/mcp_events.jsonl             (semantic_patch_applied event)

The original example directory is touched ONLY as a read source.

Usage:
    python tools/apply_state_patch.py \\
        --patch examples/alien_rover/semantic_edits/edit_001.patch.json \\
        --base-example examples/alien_rover \\
        --variant-example examples/alien_rover_v003_edit_001 \\
        --variant-scene-id alien_rover_scene_003_edit_001
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from state_patch_core import canonical_sha256, replace_at, planes_touched, PLANE_ALL  # noqa: E402
from validate_state_patch import validate_patch  # noqa: E402
from mcp_event_log import log_event  # noqa: E402


def _build_regen_report(operations: list[dict]) -> dict:
    touched = planes_touched(operations)
    affected = sorted(touched)
    unchanged = sorted(set(PLANE_ALL) - touched)
    return {
        "affected_planes": affected,
        "unchanged_planes": unchanged,
        "requires_rerender": True,
        "requires_asset_regen": "asset_manifest" in touched,
        "requires_timeline_regen": "timeline" in touched,
    }


def apply(patch: dict, base_example: Path, variant_example: Path, variant_scene_id: str | None) -> dict:
    base_scene_graph_path = base_example / "scene_graph.json"
    scene_graph = json.loads(base_scene_graph_path.read_text(encoding="utf-8"))

    base_hash_for_check = canonical_sha256(scene_graph)
    base_hash_locked = base_hash_for_check  # snapshot BEFORE any mutation, never recompute

    ok, errors = validate_patch(patch, scene_graph)
    if not ok:
        return {
            "patch_id": patch["patch_id"],
            "result": _classify_failure(errors),
            "base_scene_hash": base_hash_locked,
            "operations_count": len(patch["operations"]),
            "operations_applied": 0,
            "errors": errors,
            "applied_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }

    forked = json.loads(json.dumps(scene_graph))  # deep copy
    applied = 0
    for op in patch["operations"]:
        replace_at(forked, op["path"], op["to"])
        applied += 1

    if variant_scene_id:
        forked["scene_id"] = variant_scene_id
    elif forked["scene_id"] == scene_graph["scene_id"]:
        forked["scene_id"] = scene_graph["scene_id"] + "_" + patch["patch_id"]

    variant_example.mkdir(parents=True, exist_ok=True)
    (variant_example / "scene_graph.json").write_text(json.dumps(forked, indent=2) + "\n", encoding="utf-8")

    for sibling in ("timeline.json", "asset_manifest.json"):
        shutil.copy2(base_example / sibling, variant_example / sibling)

    base_render_plan = json.loads((base_example / "render_plan.json").read_text(encoding="utf-8"))
    variant_render_id = patch["patch_id"]
    base_render_plan["render_id"] = variant_render_id
    base_render_plan["output"]["path"] = f"outputs/videos/{variant_render_id}.mp4"
    (variant_example / "render_plan.json").write_text(json.dumps(base_render_plan, indent=2) + "\n", encoding="utf-8")

    variant_hash = canonical_sha256(forked)

    result = {
        "patch_id": patch["patch_id"],
        "result": "success",
        "base_scene_hash": base_hash_locked,
        "variant_scene_hash": variant_hash,
        "variant_scene_id": forked["scene_id"],
        "variant_dir": str(variant_example.relative_to(REPO_ROOT)).replace("\\", "/"),
        "operations_count": len(patch["operations"]),
        "operations_applied": applied,
        "errors": [],
        "applied_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "regen_report": _build_regen_report(patch["operations"]),
    }

    assert canonical_sha256(json.loads(base_scene_graph_path.read_text(encoding="utf-8"))) == base_hash_locked, \
        "INVARIANT VIOLATION: original scene_graph.json was modified during apply"

    return result


def _classify_failure(errors: list[str]) -> str:
    for label in ("schema_violation", "stale_base", "from_mismatch", "path_not_found"):
        if any(e.startswith(label) for e in errors):
            return {"schema_violation": "validation_failed", "stale_base": "stale_base",
                    "from_mismatch": "from_mismatch", "path_not_found": "path_not_found"}[label]
    return "validation_failed"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--patch", required=True)
    ap.add_argument("--base-example", required=True)
    ap.add_argument("--variant-example", required=True)
    ap.add_argument("--variant-scene-id")
    ap.add_argument("--result-out", help="Path to write PatchResult JSON (default: outputs/manifests/<patch_id>.result.json)")
    args = ap.parse_args()

    patch = json.loads(Path(args.patch).read_text(encoding="utf-8"))
    base_example = Path(args.base_example).resolve()
    variant_example = Path(args.variant_example).resolve()

    result = apply(patch, base_example, variant_example, args.variant_scene_id)

    result_out = Path(args.result_out).resolve() if args.result_out else \
                 (REPO_ROOT / "outputs" / "manifests" / f"{patch['patch_id']}.result.json")
    result_out.parent.mkdir(parents=True, exist_ok=True)
    result_out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    log_event(
        "semantic_patch_applied",
        patch_id=result["patch_id"],
        base_scene_hash=result["base_scene_hash"],
        variant_scene_hash=result.get("variant_scene_hash"),
        operations_count=result["operations_count"],
        operations_applied=result.get("operations_applied", 0),
        result=result["result"],
        variant_dir=result.get("variant_dir"),
        source_request=patch.get("source_request"),
    )

    if result["result"] == "success":
        print(f"[apply] OK — patch={result['patch_id']} variant={result['variant_dir']} ops_applied={result['operations_applied']}")
        print(f"[apply] base_hash   {result['base_scene_hash'][:16]}...")
        print(f"[apply] variant_hash {result['variant_scene_hash'][:16]}...")
        return 0

    print(f"[apply] FAIL — result={result['result']}")
    for e in result.get("errors", []):
        print(f"  - {e}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
