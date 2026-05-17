"""
Headless motion preview renderer.

Run via:
    blender --background --python blender/render_motion_preview.py -- <example_dir> <frames csv>

Builds the scene from JSON state, bakes the timeline animations exactly the
way render_scene.py does, jumps to each requested frame, renders a PNG, and
emits MOTION_EVIDENCE JSON to stdout with per-object location/rotation/scale
and per-light energy + per-material emission_strength values.

Outputs PNG to outputs/motion_previews/<state_pack_id>_<labelN>.png where
labelN is "start"/"mid"/"end" for the 3 requested frames in order.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def _arg_after_dash() -> tuple[str, list[int]]:
    if "--" not in sys.argv:
        raise SystemExit("Pass example dir + frame list after `--`, e.g. `-- examples/.../scene 1,144,288`")
    after = sys.argv[sys.argv.index("--") + 1:]
    if len(after) < 2:
        raise SystemExit("Need <example_dir> <frame_csv>")
    return after[0], [int(x) for x in after[1].split(",")]


sys.path.insert(0, str(Path(__file__).parent))
from render_scene import (  # noqa: E402  (same package)
    reset_scene, setup_world, build_objects, build_cameras, build_lights,
    apply_render_plan, bake_timeline,
)


def _sample_state(scene_graph: dict, motion_plan: dict | None) -> dict:
    state = {"objects": {}, "lights": {}, "emissions": {}}
    for o in scene_graph["objects"]:
        obj = bpy.data.objects.get(o["object_id"])
        if obj is None:
            continue
        state["objects"][o["object_id"]] = {
            "location": [round(v, 4) for v in obj.location],
            "rotation": [round(v, 4) for v in obj.rotation_euler],
            "scale":    [round(v, 4) for v in obj.scale],
        }
        bsdf = None
        if obj.data and getattr(obj.data, "materials", None):
            for slot in obj.data.materials:
                if slot and slot.use_nodes:
                    b = slot.node_tree.nodes.get("Principled BSDF")
                    if b is not None:
                        bsdf = b
                        break
        if bsdf and "Emission Strength" in bsdf.inputs:
            state["emissions"][o["object_id"]] = round(float(bsdf.inputs["Emission Strength"].default_value), 4)

    for l in scene_graph.get("lights", []):
        light = bpy.data.objects.get(l["light_id"])
        if light is None or light.type != "LIGHT":
            continue
        state["lights"][l["light_id"]] = {"energy": round(float(light.data.energy), 4)}
    return state


def main() -> None:
    example_arg, frames = _arg_after_dash()
    example_dir = Path(example_arg)
    if not example_dir.is_absolute():
        example_dir = (Path(__file__).resolve().parents[1] / example_dir).resolve()

    scene_graph    = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    asset_manifest = json.loads((example_dir / "asset_manifest.json").read_text(encoding="utf-8"))
    timeline       = json.loads((example_dir / "timeline.json").read_text(encoding="utf-8"))
    render_plan    = json.loads((example_dir / "render_plan.json").read_text(encoding="utf-8"))

    motion_plan_path = example_dir / "motion_plan.json"
    motion_plan = json.loads(motion_plan_path.read_text(encoding="utf-8")) if motion_plan_path.exists() else None

    print("[motion_preview] reset + build")
    reset_scene()
    setup_world(scene_graph)
    objects = build_objects(scene_graph, asset_manifest)
    cameras = build_cameras(scene_graph, objects)
    lights = build_lights(scene_graph)

    print("[motion_preview] apply render plan")
    repo_root = Path(__file__).resolve().parents[1]
    apply_render_plan(render_plan, repo_root)

    bpy.context.scene.render.image_settings.file_format = 'PNG'
    bpy.context.scene.render.image_settings.color_mode = 'RGBA'

    print("[motion_preview] bake timeline")
    bake_timeline(timeline, objects, cameras, lights)

    state_pack_id = example_dir.name
    out_dir = repo_root / "outputs" / "motion_previews"
    out_dir.mkdir(parents=True, exist_ok=True)

    labels = ["start", "mid", "end"][: len(frames)]
    evidence = {"state_pack_id": state_pack_id, "frames": []}

    for label, frame in zip(labels, frames):
        bpy.context.scene.frame_set(frame)
        out_path = out_dir / f"{state_pack_id}_motion_{label}.png"
        bpy.context.scene.render.filepath = str(out_path)
        bpy.ops.render.render(write_still=True)
        state = _sample_state(scene_graph, motion_plan)
        evidence["frames"].append({
            "label": label, "frame": frame,
            "path": str(out_path.relative_to(repo_root)).replace("\\", "/"),
            "size_bytes": out_path.stat().st_size if out_path.exists() else 0,
            "state": state,
        })

    print("MOTION_EVIDENCE:", json.dumps(evidence))


if __name__ == "__main__":
    main()
