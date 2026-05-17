"""
Fork variant: convert a live-scene inspection back into a scene_graph.json.

Reads inspection.json + the original scene_graph.json (as template for fields
not present in inspection, like environment + camera lens) and writes a NEW
scene_graph variant. The original scene_graph.json is never overwritten — that
is the load-bearing rule of the round-trip system.

Logs a `fork_variant` event to outputs/logs/mcp_events.jsonl.

Usage:
    python tools/mcp_export_scene_graph.py \\
        examples/alien_rover/scene_graph.json \\
        outputs/manifests/alien_rover_m2_inspection_moved.json \\
        examples/alien_rover_m2_forked/scene_graph.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from mcp_event_log import log_event  # noqa: E402


def _round_vec(v, places=6):
    return [round(float(x), places) for x in v]


def fork(scene_graph: dict, inspection: dict, new_scene_id: str | None) -> dict:
    template = json.loads(json.dumps(scene_graph))
    template["scene_id"] = new_scene_id or scene_graph["scene_id"] + "_fork"

    declared_objects = {o["object_id"]: o for o in template["objects"]}
    inspected_objects = {o["object_id"]: o for o in inspection.get("objects", [])}

    new_objects = []
    for oid, decl in declared_objects.items():
        live = inspected_objects.get(oid)
        if live is None:
            continue
        forked = json.loads(json.dumps(decl))
        forked["transform"]["location"] = _round_vec(live["location"])
        forked["transform"]["rotation"] = _round_vec(live["rotation"])
        forked["transform"]["scale"] = _round_vec(live["scale"])
        live_asset = live.get("custom_properties", {}).get("svs.asset_id")
        if live_asset:
            forked["asset_id"] = live_asset
        new_objects.append(forked)
    template["objects"] = new_objects

    declared_cameras = {c["camera_id"]: c for c in template["cameras"]}
    inspected_cameras = {c.get("object_id") or c.get("name"): c for c in inspection.get("cameras", [])}
    new_cameras = []
    for cid, decl in declared_cameras.items():
        live = inspected_cameras.get(cid)
        if live is None:
            continue
        forked = json.loads(json.dumps(decl))
        forked["location"] = _round_vec(live["location"])
        if "lens_mm" in live:
            forked["lens_mm"] = round(float(live["lens_mm"]), 4)
        new_cameras.append(forked)
    template["cameras"] = new_cameras

    declared_lights = {l["light_id"]: l for l in template["lights"]}
    inspected_lights = {l.get("object_id") or l.get("name"): l for l in inspection.get("lights", [])}
    new_lights = []
    for lid, decl in declared_lights.items():
        live = inspected_lights.get(lid)
        if live is None:
            continue
        forked = json.loads(json.dumps(decl))
        forked["location"] = _round_vec(live["location"])
        if "energy" in live:
            forked["energy"] = float(live["energy"])
        if "color" in live:
            forked["color"] = _round_vec(live["color"], places=4)
        new_lights.append(forked)
    template["lights"] = new_lights

    return template


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("original_scene_graph")
    ap.add_argument("inspection_json")
    ap.add_argument("forked_scene_graph_output")
    ap.add_argument("--new-scene-id", help="Override the forked scene_id (default: <original>_fork).")
    args = ap.parse_args()

    sg_path = Path(args.original_scene_graph).resolve()
    ins_path = Path(args.inspection_json).resolve()
    out_path = Path(args.forked_scene_graph_output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    scene_graph = json.loads(sg_path.read_text(encoding="utf-8"))
    inspection = json.loads(ins_path.read_text(encoding="utf-8"))

    forked = fork(scene_graph, inspection, args.new_scene_id)
    out_path.write_text(json.dumps(forked, indent=2) + "\n", encoding="utf-8")

    log_event(
        "fork_variant",
        operation="fork",
        target=scene_graph["scene_id"],
        forked_scene_id=forked["scene_id"],
        original=str(sg_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        inspection=str(ins_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        output=str(out_path.relative_to(REPO_ROOT)).replace("\\", "/"),
    )

    print(f"[fork] forked_scene_id={forked['scene_id']} -> {out_path.relative_to(REPO_ROOT)}")
    print(f"[fork] original {sg_path.relative_to(REPO_ROOT)} NOT modified (byte-identical).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
