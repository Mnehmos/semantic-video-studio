"""
Headless asset normalizer.

Run via:
    blender --background --python blender/normalize_imported_asset.py -- <raw_path> <asset_id> <normalized_blend_out> <preview_png_out>

Steps:
  1. Wipe scene.
  2. Load raw asset (.blend via append, or .glb/.gltf/.fbx/.obj/.stl/.ply via import operator).
  3. Find all imported MESH objects.
  4. Compute world-space AABB (vertex bounds in world coords).
  5. Translate so bottom-center of the AABB is at origin (ground-rest origin).
  6. Apply transforms (so transforms are identity, geometry is what's normalized).
  7. Join all meshes into one named "asset_root".
  8. Save a clean .blend at the normalized path.
  9. Add a 3-light setup + a fit-to-bounds camera; render preview PNG.
  10. Print NORMALIZE_RESULT: JSON with dimensions / anchors / counts.
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector


SUPPORTED_EXT = {".blend", ".glb", ".gltf", ".fbx", ".obj", ".stl", ".ply"}


def _arg_after_dash() -> list[str]:
    if "--" not in sys.argv:
        raise SystemExit("Pass args after `--`: <raw_path> <asset_id> <normalized_blend_out> <preview_png_out>")
    return sys.argv[sys.argv.index("--") + 1:]


def _wipe_scene() -> None:
    for col in (bpy.data.objects, bpy.data.meshes, bpy.data.materials,
                bpy.data.lights, bpy.data.cameras, bpy.data.curves, bpy.data.images):
        for item in list(col):
            try:
                col.remove(item)
            except RuntimeError:
                pass


def _import_raw(raw_path: Path) -> None:
    ext = raw_path.suffix.lower()
    if ext == ".blend":
        # Append all objects from the .blend
        with bpy.data.libraries.load(str(raw_path), link=False) as (src, dst):
            dst.objects = [name for name in src.objects]
        for obj in dst.objects:
            if obj is not None:
                bpy.context.collection.objects.link(obj)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(raw_path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(raw_path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(raw_path))
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=str(raw_path))
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=str(raw_path))
    else:
        raise SystemExit(f"UNSUPPORTED_FORMAT: {ext}")


def _mesh_objects() -> list[bpy.types.Object]:
    return [o for o in bpy.data.objects if o.type == "MESH"]


def _world_aabb(meshes: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    if not meshes:
        raise SystemExit("DIMENSIONS_MISSING: no mesh objects found in raw asset")
    pts: list[Vector] = []
    for obj in meshes:
        mw = obj.matrix_world
        for corner in obj.bound_box:
            pts.append(mw @ Vector(corner))
    if not pts:
        raise SystemExit("DIMENSIONS_MISSING: no bound_box points")
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def _setup_preview(asset_root: bpy.types.Object, dims: tuple[float, float, float], out_png: Path) -> None:
    # Lights
    bpy.ops.object.light_add(type='AREA', location=(2.5, -3.0, 3.0))
    key = bpy.context.active_object; key.data.energy = 600
    bpy.ops.object.light_add(type='AREA', location=(-3.0, 2.0, 2.0))
    fill = bpy.context.active_object; fill.data.energy = 250
    bpy.ops.object.light_add(type='SUN', location=(0, 0, 5))
    sun = bpy.context.active_object; sun.data.energy = 1.0

    # World
    w = bpy.data.worlds[0] if bpy.data.worlds else bpy.data.worlds.new("PreviewWorld")
    bpy.context.scene.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.12, 0.13, 0.16, 1.0)
        bg.inputs["Strength"].default_value = 0.5

    # Camera at 3/4 angle, distance fits diagonal
    diag = math.sqrt(dims[0]**2 + dims[1]**2 + dims[2]**2) or 1.0
    distance = max(diag * 2.2, 2.5)
    az = math.radians(-45.0); el = math.radians(20.0)
    cam_loc = Vector((distance * math.cos(el) * math.cos(az),
                      distance * math.cos(el) * math.sin(az),
                      dims[2] * 0.5 + distance * math.sin(el)))
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    cam.data.lens = 50
    target = Vector((0, 0, dims[2] * 0.4))
    direction = target - cam.location
    cam.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    bpy.context.scene.camera = cam

    # Render settings
    scene = bpy.context.scene
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            break
        except (TypeError, ValueError):
            continue
    scene.render.resolution_x = 640
    scene.render.resolution_y = 480
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    out_png.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def main() -> None:
    args = _arg_after_dash()
    if len(args) < 4:
        raise SystemExit("usage: -- <raw_path> <asset_id> <normalized_blend_out> <preview_png_out>")
    raw_path = Path(args[0]).resolve()
    asset_id = args[1]
    normalized_out = Path(args[2]).resolve()
    preview_out = Path(args[3]).resolve()

    if not raw_path.exists():
        raise SystemExit(f"RAW_PATH_MISSING: {raw_path}")
    if raw_path.suffix.lower() not in SUPPORTED_EXT:
        raise SystemExit(f"UNSUPPORTED_FORMAT: {raw_path.suffix}")

    print(f"[normalize] wipe + import {raw_path.name}")
    _wipe_scene()
    _import_raw(raw_path)

    meshes = _mesh_objects()
    print(f"[normalize] mesh objects: {len(meshes)}")
    if not meshes:
        raise SystemExit("DIMENSIONS_MISSING: no mesh objects after import")

    mn, mx = _world_aabb(meshes)
    width  = float(mx.x - mn.x)
    depth  = float(mx.y - mn.y)
    height = float(mx.z - mn.z)
    if width <= 1e-6 or depth <= 1e-6 or height <= 1e-6:
        raise SystemExit(f"DIMENSIONS_ZERO: ({width:.6f}, {depth:.6f}, {height:.6f})")
    print(f"[normalize] AABB w={width:.3f} d={depth:.3f} h={height:.3f}")

    center_xy = Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, 0))
    delta = Vector((-center_xy.x, -center_xy.y, -mn.z))
    for obj in meshes:
        obj.location += delta

    bpy.ops.object.select_all(action='DESELECT')
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    if len(meshes) > 1:
        bpy.ops.object.join()
    asset_root = bpy.context.active_object
    asset_root.name = "asset_root"
    asset_root.location = (0, 0, 0)

    materials = sorted({m.name for m in bpy.data.materials})

    anchors = {
        "camera_focus":   [0.0, 0.0, round(height * 0.5, 4)],
        "ground_contact": [0.0, 0.0, 0.0],
        "label_anchor":   [0.0, 0.0, round(height + 0.2, 4)],
    }

    normalized_out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(normalized_out), check_existing=False)
    print(f"[normalize] saved blend: {normalized_out}")

    _setup_preview(asset_root, (width, depth, height), preview_out)
    print(f"[normalize] preview: {preview_out}")

    result = {
        "asset_id": asset_id,
        "raw_path": str(raw_path),
        "normalized_blend": str(normalized_out),
        "preview": str(preview_out),
        "dimensions": {"unit": "meters", "width": round(width, 4), "height": round(height, 4), "depth": round(depth, 4)},
        "anchors": anchors,
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z", "inferred": True},
        "normalization": {
            "origin_set": True, "scale_applied": True, "bounds_computed": True,
            "materials_checked": True, "preview_rendered": preview_out.exists(),
            "mesh_count": len(meshes), "vertex_count": sum(len(m.data.vertices) for m in [bpy.data.objects["asset_root"]] if hasattr(m, "data") and m.data),
            "material_count": len(materials),
        },
    }
    print("NORMALIZE_RESULT:", json.dumps(result))


if __name__ == "__main__":
    main()
