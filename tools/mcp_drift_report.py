"""
Diff a scene_graph.json against an inspection.json and emit drift_report.json.

Pure host-side. No Blender connection needed; consumes the artifacts produced
by mcp_build_scene.py + mcp_inspect_scene.py.

Status:
  - "clean"          → drift_count == 0
  - "drift_detected" → drift_count >= 1
  - "missing"        → declared objects absent from live scene
  - "extra"          → live-scene objects with svs.scene_id but not in JSON

Usage:
    python tools/mcp_drift_report.py examples/alien_rover/scene_graph.json outputs/manifests/inspection.json outputs/manifests/drift.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

LOCATION_TOL = 1e-4
ROTATION_TOL = 1e-4
SCALE_TOL = 1e-4


def _close(a: list[float], b: list[float], tol: float) -> bool:
    if len(a) != len(b):
        return False
    return all(abs(float(x) - float(y)) <= tol for x, y in zip(a, b))


def diff_objects(scene_graph: dict, inspection: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Returns (diffs, missing, extra)."""
    declared_by_id = {o["object_id"]: o for o in scene_graph["objects"]}
    inspected_objects = {o["object_id"]: o for o in inspection.get("objects", [])}

    diffs: list[dict] = []
    missing: list[dict] = []
    extra: list[dict] = []

    for oid, decl in declared_by_id.items():
        live = inspected_objects.get(oid)
        if live is None:
            missing.append({"object_id": oid, "kind": "object"})
            continue
        t = decl["transform"]
        if not _close(t["location"], live["location"], LOCATION_TOL):
            diffs.append({"object_id": oid, "field": "transform.location",
                          "expected": t["location"], "actual": live["location"]})
        if not _close(t["rotation"], live["rotation"], ROTATION_TOL):
            diffs.append({"object_id": oid, "field": "transform.rotation",
                          "expected": t["rotation"], "actual": live["rotation"]})
        if not _close(t["scale"], live["scale"], SCALE_TOL):
            diffs.append({"object_id": oid, "field": "transform.scale",
                          "expected": t["scale"], "actual": live["scale"]})
        live_asset = live.get("custom_properties", {}).get("svs.asset_id")
        if live_asset and live_asset != decl["asset_id"]:
            diffs.append({"object_id": oid, "field": "asset_id",
                          "expected": decl["asset_id"], "actual": live_asset})

    declared_cam_ids = {c["camera_id"] for c in scene_graph["cameras"]}
    for cam in inspection.get("cameras", []):
        cid = cam.get("object_id") or cam.get("name")
        if cid in declared_cam_ids:
            decl = next(c for c in scene_graph["cameras"] if c["camera_id"] == cid)
            if not _close(decl["location"], cam["location"], LOCATION_TOL):
                diffs.append({"object_id": cid, "field": "camera.location",
                              "expected": decl["location"], "actual": cam["location"]})
            if abs(float(decl["lens_mm"]) - float(cam.get("lens_mm", decl["lens_mm"]))) > 1e-3:
                diffs.append({"object_id": cid, "field": "camera.lens_mm",
                              "expected": decl["lens_mm"], "actual": cam.get("lens_mm")})
    for c in scene_graph["cameras"]:
        if c["camera_id"] not in {cam.get("object_id") or cam.get("name") for cam in inspection.get("cameras", [])}:
            missing.append({"object_id": c["camera_id"], "kind": "camera"})

    declared_light_ids = {l["light_id"] for l in scene_graph["lights"]}
    inspected_light_ids = {l.get("object_id") or l.get("name") for l in inspection.get("lights", [])}
    for lid in declared_light_ids - inspected_light_ids:
        missing.append({"object_id": lid, "kind": "light"})

    scene_ids_in_live = set(inspection.get("scene_ids") or [])
    declared_scene_id = scene_graph["scene_id"]
    if scene_ids_in_live and declared_scene_id in scene_ids_in_live:
        live_obj_ids_in_scene = {
            o["object_id"]
            for o in inspection.get("objects", [])
            if o.get("custom_properties", {}).get("svs.scene_id") == declared_scene_id
        }
        for live_id in live_obj_ids_in_scene - set(declared_by_id):
            extra.append({"object_id": live_id, "kind": "object"})

    return diffs, missing, extra


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("scene_graph_json")
    ap.add_argument("inspection_json")
    ap.add_argument("drift_report_json")
    args = ap.parse_args()

    sg_path = Path(args.scene_graph_json).resolve()
    ins_path = Path(args.inspection_json).resolve()
    out_path = Path(args.drift_report_json).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    scene_graph = json.loads(sg_path.read_text(encoding="utf-8"))
    inspection = json.loads(ins_path.read_text(encoding="utf-8"))

    diffs, missing, extra = diff_objects(scene_graph, inspection)
    drift_count = len(diffs) + len(missing) + len(extra)

    if drift_count == 0:
        status = "clean"
    elif missing and not diffs and not extra:
        status = "missing"
    else:
        status = "drift_detected"

    report = {
        "status": status,
        "drift_count": drift_count,
        "scene_id": scene_graph["scene_id"],
        "compared": {
            "scene_graph": str(sg_path.relative_to(REPO_ROOT)).replace("\\", "/"),
            "inspection":  str(ins_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        },
        "diffs": diffs,
        "missing": missing,
        "extra": extra,
        "tolerances": {"location": LOCATION_TOL, "rotation": ROTATION_TOL, "scale": SCALE_TOL},
    }
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[drift] status={status} drift_count={drift_count} -> {out_path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
