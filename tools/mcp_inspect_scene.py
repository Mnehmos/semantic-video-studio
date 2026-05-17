"""
Inspect the live Blender scene and write inspection.json.

Walks bpy.data.objects, captures transform + svs.* custom properties.
Output schema matches what mcp_drift_report.py expects.

Usage:
    python tools/mcp_inspect_scene.py outputs/manifests/alien_rover_m2_inspection.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from blender_socket import run_blender_code, BlenderSocketError  # noqa: E402


INSPECT_CODE = r"""
import bpy, json

def _svs_props(o):
    props = {}
    for k in o.keys():
        if not isinstance(k, str) or not k.startswith("svs."):
            continue
        v = o[k]
        try:
            json.dumps(v)
            props[k] = v
        except TypeError:
            try:
                props[k] = list(v)
            except TypeError:
                props[k] = str(v)
    return props

def _vec(v):
    return [round(float(x), 6) for x in v]

result = {"scene_name": bpy.context.scene.name, "objects": [], "cameras": [], "lights": [], "scene_ids": []}
scene_id_set = set()

for o in bpy.data.objects:
    props = _svs_props(o)
    kind = props.get("svs.kind")
    sid = props.get("svs.scene_id")
    if sid:
        scene_id_set.add(sid)
    base = {
        "name": o.name,
        "object_id": props.get("svs.object_id", o.name),
        "type": o.type,
        "location": _vec(o.location),
        "rotation": _vec(o.rotation_euler),
        "scale": _vec(o.scale),
        "custom_properties": props,
    }
    if kind == "camera" or (o.type == "CAMERA" and not kind):
        cam = dict(base)
        if o.type == "CAMERA":
            cam["lens_mm"] = round(float(o.data.lens), 4)
        result["cameras"].append(cam)
    elif kind == "light" or (o.type == "LIGHT" and not kind):
        light = dict(base)
        if o.type == "LIGHT":
            light["light_type"] = o.data.type
            light["energy"] = round(float(o.data.energy), 4)
            light["color"] = [round(float(c), 4) for c in o.data.color]
        result["lights"].append(light)
    else:
        result["objects"].append(base)

result["scene_ids"] = sorted(scene_id_set)
print(json.dumps(result))
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Read live Blender scene and write inspection.json.")
    ap.add_argument("output_path", help="Where to write inspection.json")
    args = ap.parse_args()

    out_path = Path(args.output_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        raw = run_blender_code(INSPECT_CODE).strip().splitlines()[-1]
    except BlenderSocketError as e:
        print(f"[inspect] FAIL: {e}", file=sys.stderr)
        return 1

    inspection = json.loads(raw)
    out_path.write_text(json.dumps(inspection, indent=2) + "\n", encoding="utf-8")
    print(f"[inspect] Scene '{inspection['scene_name']}' — objects={len(inspection['objects'])} cameras={len(inspection['cameras'])} lights={len(inspection['lights'])} -> {out_path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
