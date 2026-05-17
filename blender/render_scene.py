"""
Compile cinematic state into video.

Reads scene_graph.json, asset_manifest.json, timeline.json, render_plan.json
from an example directory, builds a Blender scene of procedural proxy assets,
bakes per-frame keyframes from the timeline, and renders an MP4.

Run inside Blender:

    blender --background --python blender/render_scene.py -- examples/alien_rover

The token after `--` is the example directory (relative to repo root or absolute).
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import bpy
from mathutils import Vector


# ---------------------------------------------------------------------------
# CLI parsing
# ---------------------------------------------------------------------------

def parse_example_dir() -> Path:
    if "--" not in sys.argv:
        raise SystemExit("Pass example dir after `--`, e.g. `-- examples/alien_rover`")
    after = sys.argv[sys.argv.index("--") + 1:]
    if not after:
        raise SystemExit("Missing example dir argument after `--`")
    p = Path(after[0])
    if not p.is_absolute():
        p = (Path(__file__).resolve().parents[1] / p).resolve()
    if not p.is_dir():
        raise SystemExit(f"Not a directory: {p}")
    return p


# ---------------------------------------------------------------------------
# Scene reset
# ---------------------------------------------------------------------------

def reset_scene() -> None:
    for block_iter in (bpy.data.objects, bpy.data.meshes, bpy.data.materials,
                       bpy.data.lights, bpy.data.cameras, bpy.data.curves):
        for item in list(block_iter):
            block_iter.remove(item)


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

def make_material(name: str, base_color: tuple[float, float, float],
                  emission_color: tuple[float, float, float] = (0, 0, 0),
                  emission_strength: float = 0.0,
                  roughness: float = 0.6, metallic: float = 0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is None:
        return mat
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (*emission_color, 1.0)
    elif "Emission" in bsdf.inputs:
        bsdf.inputs["Emission"].default_value = (*emission_color, 1.0)
    if "Emission Strength" in bsdf.inputs:
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    return mat


# ---------------------------------------------------------------------------
# Procedural asset generators
# ---------------------------------------------------------------------------

def gen_primitive_ground(asset: dict):
    bpy.ops.mesh.primitive_plane_add(size=80)
    obj = bpy.context.active_object
    mat = make_material(f"{asset['asset_id']}_mat",
                        base_color=(0.18, 0.10, 0.22),
                        emission_color=(0.45, 0.20, 0.6),
                        emission_strength=0.15,
                        roughness=0.9)
    obj.data.materials.append(mat)
    return obj


def gen_primitive_rover(asset: dict):
    parts = []

    bpy.ops.mesh.primitive_cube_add(size=1)
    body = bpy.context.active_object
    body.scale = (0.7, 1.0, 0.25)
    body.location = (0, 0, 0.4)
    body_mat = make_material(f"{asset['asset_id']}_body",
                             base_color=(0.85, 0.6, 0.25),
                             roughness=0.4, metallic=0.6)
    body.data.materials.append(body_mat)
    parts.append(body)

    bpy.ops.mesh.primitive_cube_add(size=1)
    cab = bpy.context.active_object
    cab.scale = (0.45, 0.5, 0.18)
    cab.location = (0, -0.1, 0.75)
    cab_mat = make_material(f"{asset['asset_id']}_cab",
                            base_color=(0.15, 0.4, 0.7),
                            emission_color=(0.2, 0.5, 1.0),
                            emission_strength=0.6,
                            roughness=0.2, metallic=0.3)
    cab.data.materials.append(cab_mat)
    parts.append(cab)

    wheel_mat = make_material(f"{asset['asset_id']}_wheel",
                              base_color=(0.05, 0.05, 0.05),
                              roughness=0.85)
    wheel_offsets = [(-0.55, -0.7, 0.18), (0.55, -0.7, 0.18),
                     (-0.55,  0.7, 0.18), (0.55,  0.7, 0.18)]
    for (wx, wy, wz) in wheel_offsets:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=0.12,
                                            rotation=(0, math.radians(90), 0))
        w = bpy.context.active_object
        w.location = (wx, wy, wz)
        w.data.materials.append(wheel_mat)
        parts.append(w)

    bpy.ops.object.select_all(action='DESELECT')
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    rover = bpy.context.active_object
    rover.location = (0, 0, 0)
    return rover


def gen_primitive_monolith(asset: dict):
    bpy.ops.mesh.primitive_cube_add(size=1)
    obj = bpy.context.active_object
    obj.scale = (0.6, 0.2, 1.0)
    mat = make_material(f"{asset['asset_id']}_mat",
                        base_color=(0.02, 0.02, 0.025),
                        emission_color=(0.55, 0.20, 1.0),
                        emission_strength=0.2,
                        roughness=0.15, metallic=0.5)
    obj.data.materials.append(mat)
    return obj


def gen_primitive_sphere(asset: dict):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, segments=32, ring_count=16)
    obj = bpy.context.active_object
    bpy.ops.object.shade_smooth()
    mat = make_material(f"{asset['asset_id']}_mat",
                        base_color=(0.9, 0.85, 0.7),
                        emission_color=(1.0, 0.8, 0.55),
                        emission_strength=2.5,
                        roughness=0.6)
    obj.data.materials.append(mat)
    return obj


def gen_primitive_rover_v002(asset: dict):
    """Upgraded low-poly rover: chassis + cab w/ emissive windows + 4 wheels +
    antenna mast + 2 emissive headlights. Same external interface
    (anchors/capabilities) as primitive_rover so it drops into the same
    timeline."""
    parts = []

    bpy.ops.mesh.primitive_cube_add(size=1)
    chassis = bpy.context.active_object
    chassis.scale = (0.75, 1.1, 0.22)
    chassis.location = (0, 0, 0.35)
    chassis_mat = make_material(f"{asset['asset_id']}_chassis",
                                base_color=(0.78, 0.55, 0.22),
                                roughness=0.35, metallic=0.7)
    chassis.data.materials.append(chassis_mat)
    parts.append(chassis)

    bpy.ops.mesh.primitive_cube_add(size=1)
    cab = bpy.context.active_object
    cab.scale = (0.5, 0.55, 0.22)
    cab.location = (0, -0.08, 0.78)
    cab_mat = make_material(f"{asset['asset_id']}_cab",
                            base_color=(0.08, 0.12, 0.18),
                            roughness=0.3, metallic=0.4)
    cab.data.materials.append(cab_mat)
    parts.append(cab)

    bpy.ops.mesh.primitive_cube_add(size=1)
    window = bpy.context.active_object
    window.scale = (0.46, 0.18, 0.16)
    window.location = (0, -0.42, 0.78)
    window_mat = make_material(f"{asset['asset_id']}_window",
                               base_color=(0.1, 0.5, 0.95),
                               emission_color=(0.4, 0.85, 1.0),
                               emission_strength=2.0,
                               roughness=0.15, metallic=0.0)
    window.data.materials.append(window_mat)
    parts.append(window)

    wheel_mat = make_material(f"{asset['asset_id']}_wheel",
                              base_color=(0.04, 0.04, 0.04),
                              roughness=0.85)
    tread_mat = make_material(f"{asset['asset_id']}_hub",
                              base_color=(0.6, 0.6, 0.65),
                              roughness=0.35, metallic=0.8)
    wheel_specs = [(-0.6, -0.78, 0.22), (0.6, -0.78, 0.22),
                   (-0.6,  0.78, 0.22), (0.6,  0.78, 0.22)]
    for (wx, wy, wz) in wheel_specs:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.22, depth=0.16, vertices=20,
                                            rotation=(0, math.radians(90), 0))
        w = bpy.context.active_object
        w.location = (wx, wy, wz)
        w.data.materials.append(wheel_mat)
        parts.append(w)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.10, depth=0.18, vertices=12,
                                            rotation=(0, math.radians(90), 0))
        h = bpy.context.active_object
        h.location = (wx, wy, wz)
        h.data.materials.append(tread_mat)
        parts.append(h)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.03, depth=0.9, vertices=10)
    mast = bpy.context.active_object
    mast.location = (0.25, 0.3, 1.25)
    mast.data.materials.append(tread_mat)
    parts.append(mast)

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.06, segments=10, ring_count=8)
    tip = bpy.context.active_object
    tip.location = (0.25, 0.3, 1.72)
    tip_mat = make_material(f"{asset['asset_id']}_tip",
                            base_color=(1.0, 0.3, 0.3),
                            emission_color=(1.0, 0.4, 0.4),
                            emission_strength=4.0)
    tip.data.materials.append(tip_mat)
    parts.append(tip)

    headlight_mat = make_material(f"{asset['asset_id']}_headlight",
                                  base_color=(1.0, 0.95, 0.7),
                                  emission_color=(1.0, 0.95, 0.7),
                                  emission_strength=6.0)
    for hx in (-0.35, 0.35):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.09, segments=12, ring_count=10)
        head = bpy.context.active_object
        head.location = (hx, -0.85, 0.45)
        head.data.materials.append(headlight_mat)
        parts.append(head)

    bpy.ops.object.select_all(action='DESELECT')
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = chassis
    bpy.ops.object.join()
    rover = bpy.context.active_object
    rover.location = (0, 0, 0)
    return rover


def gen_primitive_greenhouse(asset: dict):
    """Low-poly Martian greenhouse: stone foundation ring + glass dome.
    Anchors: camera_focus at dome center; ground_contact at base center.
    Capabilities: scale.grow (used by object.scale_animate)."""
    parts = []

    bpy.ops.mesh.primitive_cylinder_add(radius=1.4, depth=0.3, vertices=12)
    base = bpy.context.active_object
    base.location = (0, 0, 0.15)
    base_mat = make_material(f"{asset['asset_id']}_base",
                             base_color=(0.32, 0.22, 0.18),
                             roughness=0.85)
    base.data.materials.append(base_mat)
    parts.append(base)

    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.3, segments=20, ring_count=10)
    dome = bpy.context.active_object
    dome.location = (0, 0, 0.3)
    bpy.ops.object.shade_smooth()
    dome.scale = (1.0, 1.0, 0.85)
    dome_mat = make_material(f"{asset['asset_id']}_dome",
                             base_color=(0.45, 0.85, 0.9),
                             emission_color=(0.25, 0.7, 0.85),
                             emission_strength=0.8,
                             roughness=0.15, metallic=0.1)
    dome.data.materials.append(dome_mat)
    parts.append(dome)

    frame_mat = make_material(f"{asset['asset_id']}_frame",
                              base_color=(0.85, 0.85, 0.9),
                              roughness=0.3, metallic=0.7)
    for angle_deg in (0, 60, 120, 180, 240, 300):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.04, depth=2.4, vertices=6,
                                            rotation=(math.radians(90), 0, math.radians(angle_deg)))
        rib = bpy.context.active_object
        rib.location = (
            math.cos(math.radians(angle_deg)) * 0,
            math.sin(math.radians(angle_deg)) * 0,
            0.9,
        )
        rib.data.materials.append(frame_mat)
        parts.append(rib)

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.18, segments=10, ring_count=8)
    beacon = bpy.context.active_object
    beacon.location = (0, 0, 1.45)
    beacon_mat = make_material(f"{asset['asset_id']}_beacon",
                               base_color=(1.0, 0.4, 0.3),
                               emission_color=(1.0, 0.5, 0.3),
                               emission_strength=5.0)
    beacon.data.materials.append(beacon_mat)
    parts.append(beacon)

    bpy.ops.object.select_all(action='DESELECT')
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = base
    bpy.ops.object.join()
    g = bpy.context.active_object
    g.location = (0, 0, 0)
    return g


def gen_primitive_drone(asset: dict):
    """Small low-poly maintenance drone: flat hex body + 4 rotor arms + underbelly light.
    Anchors: camera_focus at body center; orbit_origin at body center.
    Capabilities: orbit, hover."""
    parts = []

    bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=0.08, vertices=6)
    body = bpy.context.active_object
    body.location = (0, 0, 0)
    body_mat = make_material(f"{asset['asset_id']}_body",
                             base_color=(0.18, 0.2, 0.25),
                             roughness=0.4, metallic=0.6)
    body.data.materials.append(body_mat)
    parts.append(body)

    arm_mat = make_material(f"{asset['asset_id']}_arm",
                            base_color=(0.45, 0.45, 0.5),
                            roughness=0.45, metallic=0.5)
    rotor_mat = make_material(f"{asset['asset_id']}_rotor",
                              base_color=(0.1, 0.1, 0.12),
                              roughness=0.7)
    for (dx, dy) in [(0.22, 0.22), (-0.22, 0.22), (0.22, -0.22), (-0.22, -0.22)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.022, depth=0.3, vertices=6)
        arm = bpy.context.active_object
        arm.rotation_euler = (math.radians(90), 0, math.atan2(dy, dx))
        arm.location = (dx * 0.5, dy * 0.5, 0.02)
        arm.data.materials.append(arm_mat)
        parts.append(arm)

        bpy.ops.mesh.primitive_cylinder_add(radius=0.13, depth=0.02, vertices=12)
        rotor = bpy.context.active_object
        rotor.location = (dx, dy, 0.06)
        rotor.data.materials.append(rotor_mat)
        parts.append(rotor)

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.05, segments=10, ring_count=6)
    nav = bpy.context.active_object
    nav.location = (0, 0, -0.07)
    nav_mat = make_material(f"{asset['asset_id']}_nav",
                            base_color=(0.2, 1.0, 0.4),
                            emission_color=(0.2, 1.0, 0.4),
                            emission_strength=8.0)
    nav.data.materials.append(nav_mat)
    parts.append(nav)

    bpy.ops.object.select_all(action='DESELECT')
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    d = bpy.context.active_object
    d.location = (0, 0, 0)
    return d


def gen_primitive_mars_terrain(asset: dict):
    """Rust-colored Martian ground plane. Wide and low-poly; warm rim emission
    suggests Mars sunset without needing HDRI.
    Anchors: origin at center. Capabilities: environment.ground."""
    bpy.ops.mesh.primitive_plane_add(size=80)
    o = bpy.context.active_object
    mat = make_material(f"{asset['asset_id']}_mat",
                        base_color=(0.55, 0.20, 0.12),
                        emission_color=(0.65, 0.18, 0.08),
                        emission_strength=0.12,
                        roughness=0.95)
    o.data.materials.append(mat)
    return o


def _join_named(parts, active, name_obj):
    bpy.ops.object.select_all(action='DESELECT')
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    o = bpy.context.active_object
    o.location = (0, 0, 0)
    return o


def gen_primitive_crystal_tree(asset: dict):
    parts = []
    base_mat = make_material(f"{asset['asset_id']}_base", base_color=(0.15, 0.12, 0.18), roughness=0.85)
    crystal_mat = make_material(f"{asset['asset_id']}_crystal",
                                base_color=(0.55, 0.85, 0.95), emission_color=(0.45, 0.85, 1.0),
                                emission_strength=4.0, roughness=0.1, metallic=0.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.35, depth=0.15, vertices=6)
    base = bpy.context.active_object; base.location = (0, 0, 0.075)
    base.data.materials.append(base_mat); parts.append(base)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=2.0, vertices=6)
    trunk = bpy.context.active_object; trunk.location = (0, 0, 1.15)
    trunk.data.materials.append(crystal_mat); parts.append(trunk)
    for (dx, dy, sz, dz) in [(0.12, 0.0, 0.7, 1.7), (-0.10, 0.05, 0.55, 1.45), (0.03, -0.13, 0.5, 1.85)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.07, depth=sz, vertices=6, rotation=(math.radians(20), 0, math.radians(45)))
        b = bpy.context.active_object; b.location = (dx, dy, dz)
        b.data.materials.append(crystal_mat); parts.append(b)
    return _join_named(parts, base, asset["asset_id"])


def gen_primitive_crystal_forest(asset: dict):
    parts = []
    base_mat = make_material(f"{asset['asset_id']}_ground", base_color=(0.12, 0.10, 0.18), emission_color=(0.2, 0.15, 0.35), emission_strength=0.25, roughness=0.85)
    crystal_mat = make_material(f"{asset['asset_id']}_crystal",
                                base_color=(0.55, 0.85, 0.95), emission_color=(0.45, 0.85, 1.0),
                                emission_strength=4.5, roughness=0.1)
    bpy.ops.mesh.primitive_plane_add(size=8)
    ground = bpy.context.active_object
    ground.data.materials.append(base_mat); parts.append(ground)
    positions = [(-2.2, -1.5, 0), (1.8, -1.0, 0), (-0.5, 1.7, 0), (2.4, 1.6, 0), (-2.6, 1.2, 0), (0.6, -2.1, 0)]
    heights  = [1.6, 2.4, 1.2, 1.9, 2.1, 1.4]
    for (x, y, z), h in zip(positions, heights):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=h, vertices=6)
        c = bpy.context.active_object; c.location = (x, y, z + h / 2)
        c.data.materials.append(crystal_mat); parts.append(c)
    return _join_named(parts, ground, asset["asset_id"])


def gen_primitive_orbital_station(asset: dict):
    parts = []
    hull_mat = make_material(f"{asset['asset_id']}_hull", base_color=(0.65, 0.68, 0.72), roughness=0.3, metallic=0.8)
    window_mat = make_material(f"{asset['asset_id']}_windows", base_color=(0.2, 0.6, 1.0), emission_color=(0.3, 0.7, 1.0), emission_strength=3.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.6, depth=1.2, vertices=16, rotation=(math.radians(90), 0, 0))
    core = bpy.context.active_object
    core.data.materials.append(hull_mat); parts.append(core)
    bpy.ops.mesh.primitive_torus_add(major_radius=1.6, minor_radius=0.15, major_segments=20, minor_segments=8)
    ring = bpy.context.active_object
    ring.data.materials.append(hull_mat); parts.append(ring)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.35, segments=12, ring_count=8)
    nose = bpy.context.active_object; nose.location = (0, 0.85, 0)
    nose.data.materials.append(window_mat); parts.append(nose)
    for (sx, sy) in [(-1.4, 0), (1.4, 0)]:
        bpy.ops.mesh.primitive_cube_add(size=1)
        spoke = bpy.context.active_object
        spoke.scale = (0.18, 0.18, 0.04); spoke.location = (sx, sy, 0)
        spoke.data.materials.append(hull_mat); parts.append(spoke)
    return _join_named(parts, core, asset["asset_id"])


def gen_primitive_solar_panel(asset: dict):
    parts = []
    frame_mat = make_material(f"{asset['asset_id']}_frame", base_color=(0.65, 0.65, 0.7), roughness=0.3, metallic=0.8)
    panel_mat = make_material(f"{asset['asset_id']}_panel", base_color=(0.05, 0.15, 0.35), emission_color=(0.1, 0.4, 0.9), emission_strength=2.0, roughness=0.2, metallic=0.4)
    bpy.ops.mesh.primitive_cube_add(size=1)
    panel = bpy.context.active_object
    panel.scale = (1.2, 0.6, 0.03); panel.location = (0, 0, 0)
    panel.data.materials.append(panel_mat); parts.append(panel)
    for (dx, dy) in [(-1.18, 0), (1.18, 0)]:
        bpy.ops.mesh.primitive_cube_add(size=1)
        rail = bpy.context.active_object
        rail.scale = (0.04, 0.6, 0.045); rail.location = (dx, dy, 0)
        rail.data.materials.append(frame_mat); parts.append(rail)
    return _join_named(parts, panel, asset["asset_id"])


def gen_primitive_research_base(asset: dict):
    parts = []
    hull_mat = make_material(f"{asset['asset_id']}_hull", base_color=(0.55, 0.6, 0.65), roughness=0.35, metallic=0.5)
    dome_mat = make_material(f"{asset['asset_id']}_dome", base_color=(0.2, 0.55, 0.8), emission_color=(0.2, 0.6, 0.95), emission_strength=1.4, roughness=0.15)
    light_mat = make_material(f"{asset['asset_id']}_strip", base_color=(0.95, 0.95, 0.85), emission_color=(0.95, 0.95, 0.7), emission_strength=8.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=1.6, depth=0.4, vertices=16)
    base = bpy.context.active_object; base.location = (0, 0, 0.2)
    base.data.materials.append(hull_mat); parts.append(base)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.3, segments=20, ring_count=10)
    dome = bpy.context.active_object; dome.location = (0, 0, 0.4); dome.scale = (1.0, 1.0, 0.6); bpy.ops.object.shade_smooth()
    dome.data.materials.append(dome_mat); parts.append(dome)
    for i in range(6):
        a = i * math.pi / 3
        bpy.ops.mesh.primitive_cube_add(size=1)
        strip = bpy.context.active_object
        strip.scale = (0.6, 0.05, 0.05)
        strip.location = (1.45 * math.cos(a), 1.45 * math.sin(a), 0.42)
        strip.rotation_euler = (0, 0, a)
        strip.data.materials.append(light_mat); parts.append(strip)
    return _join_named(parts, base, asset["asset_id"])


def gen_primitive_submersible_drone(asset: dict):
    parts = []
    hull_mat = make_material(f"{asset['asset_id']}_hull", base_color=(0.18, 0.32, 0.38), roughness=0.45, metallic=0.6)
    glass_mat = make_material(f"{asset['asset_id']}_dome", base_color=(0.2, 0.7, 0.95), emission_color=(0.4, 0.85, 1.0), emission_strength=3.0, roughness=0.15)
    light_mat = make_material(f"{asset['asset_id']}_headlight", base_color=(1.0, 0.95, 0.7), emission_color=(1.0, 0.95, 0.7), emission_strength=10.0)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.35, segments=14, ring_count=8)
    body = bpy.context.active_object; body.scale = (1.6, 1.0, 0.7); bpy.ops.object.shade_smooth()
    body.data.materials.append(hull_mat); parts.append(body)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.18, segments=12, ring_count=8)
    cabin = bpy.context.active_object; cabin.location = (-0.18, 0, 0.18); cabin.scale = (1.0, 1.2, 0.7); bpy.ops.object.shade_smooth()
    cabin.data.materials.append(glass_mat); parts.append(cabin)
    for sx in (-0.55, 0.55):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.07, segments=8, ring_count=6)
        hd = bpy.context.active_object; hd.location = (sx, -0.32, -0.05)
        hd.data.materials.append(light_mat); parts.append(hd)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.12, depth=0.06, vertices=8)
    prop = bpy.context.active_object; prop.location = (0.55, 0, 0)
    prop.data.materials.append(hull_mat); parts.append(prop)
    return _join_named(parts, body, asset["asset_id"])


def gen_primitive_floating_castle(asset: dict):
    parts = []
    stone_mat = make_material(f"{asset['asset_id']}_stone", base_color=(0.55, 0.50, 0.55), roughness=0.85)
    spire_mat = make_material(f"{asset['asset_id']}_spire", base_color=(0.4, 0.30, 0.45), emission_color=(0.55, 0.40, 0.85), emission_strength=0.6, roughness=0.6)
    window_mat = make_material(f"{asset['asset_id']}_window", base_color=(1.0, 0.85, 0.5), emission_color=(1.0, 0.85, 0.5), emission_strength=6.0)
    bpy.ops.mesh.primitive_cube_add(size=1)
    base = bpy.context.active_object; base.scale = (1.4, 1.4, 0.45); base.location = (0, 0, 0.225)
    base.data.materials.append(stone_mat); parts.append(base)
    bpy.ops.mesh.primitive_cube_add(size=1)
    main = bpy.context.active_object; main.scale = (1.0, 1.0, 0.9); main.location = (0, 0, 0.95)
    main.data.materials.append(stone_mat); parts.append(main)
    for (sx, sy) in [(-0.55, -0.55), (-0.55, 0.55), (0.55, -0.55), (0.55, 0.55)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=1.8, vertices=8)
        tower = bpy.context.active_object; tower.location = (sx, sy, 1.4)
        tower.data.materials.append(stone_mat); parts.append(tower)
        bpy.ops.mesh.primitive_cone_add(radius1=0.22, depth=0.5, vertices=8)
        cap = bpy.context.active_object; cap.location = (sx, sy, 2.55)
        cap.data.materials.append(spire_mat); parts.append(cap)
    for (wx, wy, wz) in [(0, -1.0, 1.0), (1.0, 0, 1.0), (-1.0, 0, 1.0)]:
        bpy.ops.mesh.primitive_cube_add(size=1)
        w = bpy.context.active_object; w.scale = (0.12, 0.12, 0.2); w.location = (wx, wy, wz)
        w.data.materials.append(window_mat); parts.append(w)
    return _join_named(parts, base, asset["asset_id"])


def gen_primitive_storm_clouds(asset: dict):
    parts = []
    cloud_mat = make_material(f"{asset['asset_id']}_cloud", base_color=(0.18, 0.18, 0.22), roughness=0.95)
    edge_mat = make_material(f"{asset['asset_id']}_edge", base_color=(0.30, 0.30, 0.38), emission_color=(0.6, 0.55, 0.85), emission_strength=0.4, roughness=0.95)
    for (px, py, scale_xy, scale_z, z, mat) in [
        (0, 0, 8.0, 0.6, -2.0, cloud_mat),
        (-3, 2, 3.0, 0.35, -1.4, edge_mat),
        (3, -2, 3.5, 0.45, -1.6, edge_mat),
        (-2, -3, 2.5, 0.25, -1.2, edge_mat),
    ]:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, segments=14, ring_count=8)
        c = bpy.context.active_object
        c.scale = (scale_xy, scale_xy, scale_z); c.location = (px, py, z); bpy.ops.object.shade_smooth()
        c.data.materials.append(mat); parts.append(c)
    base = parts[0]
    return _join_named(parts, base, asset["asset_id"])


def gen_primitive_lightning(asset: dict):
    parts = []
    bolt_mat = make_material(f"{asset['asset_id']}_bolt", base_color=(1.0, 1.0, 1.0), emission_color=(0.85, 0.85, 1.0), emission_strength=20.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.06, depth=6.0, vertices=6)
    bolt = bpy.context.active_object
    bolt.data.materials.append(bolt_mat); parts.append(bolt)
    for (offset_z, dx) in [(1.5, 0.3), (-0.8, -0.25)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.04, depth=0.8, vertices=6, rotation=(0, math.radians(25), 0))
        b = bpy.context.active_object; b.location = (dx, 0, offset_z)
        b.data.materials.append(bolt_mat); parts.append(b)
    return _join_named(parts, bolt, asset["asset_id"])


def gen_primitive_planet(asset: dict):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=2.5, segments=36, ring_count=18)
    o = bpy.context.active_object
    bpy.ops.object.shade_smooth()
    mat = make_material(f"{asset['asset_id']}_mat",
                        base_color=(0.65, 0.30, 0.20),
                        emission_color=(0.85, 0.35, 0.20),
                        emission_strength=0.7, roughness=0.85)
    o.data.materials.append(mat)
    return o


def gen_load_normalized_blend(asset: dict):
    """Append the 'asset_root' object from the asset's normalized .blend and
    return it. The build script will rename + transform it like any other
    generated object."""
    paths = asset.get("paths", {}) or {}
    rel = paths.get("normalized_blend")
    if not rel:
        raise RuntimeError(f"load_normalized_blend: asset {asset.get('asset_id')} has no paths.normalized_blend")
    repo_root = Path(__file__).resolve().parents[1]
    blend_path = Path(rel) if Path(rel).is_absolute() else (repo_root / rel)
    if not blend_path.exists():
        raise RuntimeError(f"load_normalized_blend: normalized_blend missing on disk: {blend_path}")
    with bpy.data.libraries.load(str(blend_path), link=False) as (src, dst):
        candidates = list(src.objects)
        if "asset_root" in candidates:
            dst.objects = ["asset_root"]
        elif candidates:
            dst.objects = [candidates[0]]
    appended = [o for o in dst.objects if o is not None]
    if not appended:
        raise RuntimeError(f"load_normalized_blend: no objects in {blend_path}")
    obj = appended[0]
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    return obj


GENERATORS = {
    "primitive_ground":            gen_primitive_ground,
    "primitive_rover":             gen_primitive_rover,
    "primitive_rover_v002":        gen_primitive_rover_v002,
    "primitive_monolith":          gen_primitive_monolith,
    "primitive_sphere":            gen_primitive_sphere,
    "primitive_greenhouse":        gen_primitive_greenhouse,
    "primitive_drone":             gen_primitive_drone,
    "primitive_mars_terrain":      gen_primitive_mars_terrain,
    "primitive_crystal_tree":      gen_primitive_crystal_tree,
    "primitive_crystal_forest":    gen_primitive_crystal_forest,
    "primitive_orbital_station":   gen_primitive_orbital_station,
    "primitive_solar_panel":       gen_primitive_solar_panel,
    "primitive_research_base":     gen_primitive_research_base,
    "primitive_submersible_drone": gen_primitive_submersible_drone,
    "primitive_floating_castle":   gen_primitive_floating_castle,
    "primitive_storm_clouds":      gen_primitive_storm_clouds,
    "primitive_lightning":         gen_primitive_lightning,
    "primitive_planet":            gen_primitive_planet,
    "load_normalized_blend":       gen_load_normalized_blend,
}


# ---------------------------------------------------------------------------
# Scene assembly
# ---------------------------------------------------------------------------

def build_objects(scene_graph: dict, asset_manifest: dict):
    asset_by_id = {a["asset_id"]: a for a in asset_manifest["assets"]}
    objects: dict[str, bpy.types.Object] = {}
    for spec in scene_graph["objects"]:
        asset = asset_by_id[spec["asset_id"]]
        gen = GENERATORS.get(asset["generator"])
        if gen is None:
            raise SystemExit(f"Unknown generator: {asset['generator']}")
        obj = gen(asset)
        obj.name = spec["object_id"]
        t = spec["transform"]
        obj.location = Vector(t["location"])
        obj.rotation_euler = Vector(t["rotation"])
        obj.scale = Vector(t["scale"])
        objects[spec["object_id"]] = obj
    return objects


def build_cameras(scene_graph: dict, objects: dict):
    cameras: dict[str, bpy.types.Object] = {}
    for spec in scene_graph["cameras"]:
        bpy.ops.object.camera_add(location=Vector(spec["location"]))
        cam = bpy.context.active_object
        cam.name = spec["camera_id"]
        cam.data.lens = spec["lens_mm"]
        if "look_at" in spec and spec["look_at"] in objects:
            target = objects[spec["look_at"]]
            cam.rotation_euler = look_at_euler(cam.location, target.location + Vector((0, 0, 0.6)))
        cameras[spec["camera_id"]] = cam
    bpy.context.scene.camera = next(iter(cameras.values()))
    return cameras


def build_lights(scene_graph: dict):
    lights: dict[str, bpy.types.Object] = {}
    for spec in scene_graph["lights"]:
        bpy.ops.object.light_add(type=spec["type"].upper(), location=Vector(spec["location"]))
        light = bpy.context.active_object
        light.name = spec["light_id"]
        if "energy" in spec:
            light.data.energy = spec["energy"]
        if "color" in spec:
            light.data.color = tuple(spec["color"])
        lights[spec["light_id"]] = light
    return lights


# ---------------------------------------------------------------------------
# Look-at
# ---------------------------------------------------------------------------

def look_at_euler(cam_pos, target_pos):
    direction = (Vector(target_pos) - Vector(cam_pos))
    if direction.length == 0:
        return (0.0, 0.0, 0.0)
    return direction.to_track_quat('-Z', 'Y').to_euler()


# ---------------------------------------------------------------------------
# Timeline baking
# ---------------------------------------------------------------------------

def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_vec(a, b, t):
    return [lerp(a[i], b[i], t) for i in range(3)]


def get_principled(obj):
    if not obj.data or not getattr(obj.data, "materials", None):
        return None
    for slot in obj.data.materials:
        if slot is None or not slot.use_nodes:
            continue
        bsdf = slot.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            return bsdf
    return None


def label_key(action: dict) -> str:
    return f"{action['text']}|{action['duration_seconds']}"


def label_object_name(action: dict) -> str:
    safe = "".join(ch.lower() if ch.isalnum() else "_" for ch in action["text"])
    safe = "_".join(part for part in safe.split("_") if part)[:48] or "label"
    return f"svs_label_{safe}"


def prepare_labels(timeline: dict) -> dict[str, bpy.types.Object]:
    labels: dict[str, bpy.types.Object] = {}
    for beat in timeline["beats"]:
        for action in beat["actions"]:
            if action["type"] != "label.show":
                continue
            key = label_key(action)
            if key in labels:
                continue
            bpy.ops.object.text_add(location=(0, 0, 0))
            label = bpy.context.active_object
            label.name = label_object_name(action)
            label.data.name = f"{label.name}_curve"
            label.data.body = action["text"]
            label.data.align_x = "CENTER"
            label.data.align_y = "CENTER"
            label.data.size = 0.32
            label.data.materials.append(make_material(
                f"{label.name}_mat",
                base_color=(1.0, 1.0, 1.0),
                emission_color=(1.0, 1.0, 1.0),
                emission_strength=1.8,
                roughness=0.4,
            ))
            label.hide_viewport = True
            label.hide_render = True
            labels[key] = label
    return labels


def hide_labels(labels: dict[str, bpy.types.Object], frame: int) -> None:
    for label in labels.values():
        label.hide_viewport = True
        label.hide_render = True
        label.keyframe_insert(data_path="hide_viewport", frame=frame)
        label.keyframe_insert(data_path="hide_render", frame=frame)


def place_label_for_camera(label, cameras: dict) -> None:
    cam = bpy.context.scene.camera
    if cam is None and cameras:
        cam = next(iter(cameras.values()))
    if cam is None:
        label.location = Vector((0, -4, 3))
        label.rotation_euler = (math.radians(70), 0, 0)
        return

    quat = cam.matrix_world.to_quaternion()
    forward = quat @ Vector((0, 0, -1))
    up = quat @ Vector((0, 1, 0))
    label.location = cam.location + forward * 4.0 - up * 0.85
    label.rotation_euler = cam.rotation_euler


def bake_timeline(timeline: dict, objects: dict, cameras: dict, lights: dict):
    fps = timeline["fps"]
    duration = timeline["duration_seconds"]
    total_frames = int(round(duration * fps))
    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = total_frames
    bpy.context.scene.render.fps = fps

    beats = sorted(timeline["beats"], key=lambda b: b["start"])
    initial_locations = {name: list(obj.location) for name, obj in objects.items()}
    labels = prepare_labels(timeline)

    for frame in range(1, total_frames + 1):
        t_seconds = (frame - 1) / fps
        bpy.context.scene.frame_set(frame)
        active_camera_target_obj_id = None
        hide_labels(labels, frame)

        for beat in beats:
            if beat["start"] - 1e-6 <= t_seconds <= beat["end"] + 1e-6:
                beat_duration = max(beat["end"] - beat["start"], 1e-6)
                local_t = 0.0 if beat["end"] == beat["start"] else \
                          max(0.0, min(1.0, (t_seconds - beat["start"]) / beat_duration))
                for action in beat["actions"]:
                    apply_action(action, local_t, frame, objects, cameras, lights,
                                 beat_duration=beat_duration, initial_locations=initial_locations,
                                 labels=labels)
                    if action["type"] == "camera.look_at":
                        active_camera_target_obj_id = action["target_object_id"]
                    elif action["type"] == "camera.dolly" and "look_at" in action:
                        active_camera_target_obj_id = action["look_at"]

        if active_camera_target_obj_id and active_camera_target_obj_id in objects:
            for cam in cameras.values():
                target = objects[active_camera_target_obj_id]
                target_anchor = target.location + Vector((0, 0, 0.6))
                cam.rotation_euler = look_at_euler(cam.location, target_anchor)
                cam.keyframe_insert(data_path="rotation_euler", frame=frame)


def apply_action(action: dict, local_t: float, frame: int,
                 objects: dict, cameras: dict, lights: dict,
                 beat_duration: float = 1.0, initial_locations: dict | None = None,
                 labels: dict[str, bpy.types.Object] | None = None) -> None:
    t = action["type"]

    if t == "object.translate" or t == "object.follow_path":
        obj = objects.get(action["object_id"])
        if obj is None:
            return
        obj.location = Vector(lerp_vec(action["from"], action["to"], local_t))
        obj.keyframe_insert(data_path="location", frame=frame)

    elif t == "object.rotate":
        obj = objects.get(action["object_id"])
        if obj is None:
            return
        obj.rotation_euler = Vector(lerp_vec(action["from"], action["to"], local_t))
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)

    elif t == "object.scale_animate":
        obj = objects.get(action["object_id"])
        if obj is None:
            return
        obj.scale = Vector(lerp_vec(action["from"], action["to"], local_t))
        obj.keyframe_insert(data_path="scale", frame=frame)

    elif t == "object.orbit":
        obj = objects.get(action["object_id"])
        if obj is None:
            return
        center = Vector(action["center"])
        radius = float(action["radius"])
        revs = float(action.get("revolutions", 1.0))
        phase_rad = math.radians(float(action.get("phase_degrees", 0.0)))
        height_offset = float(action.get("height_offset", 0.0))
        axis = action.get("axis", "z")
        angle = phase_rad + revs * 2 * math.pi * local_t
        if axis == "z":
            obj.location = Vector((center.x + radius * math.cos(angle),
                                   center.y + radius * math.sin(angle),
                                   center.z + height_offset))
        elif axis == "y":
            obj.location = Vector((center.x + radius * math.cos(angle),
                                   center.y + height_offset,
                                   center.z + radius * math.sin(angle)))
        else:  # axis == "x"
            obj.location = Vector((center.x + height_offset,
                                   center.y + radius * math.cos(angle),
                                   center.z + radius * math.sin(angle)))
        obj.keyframe_insert(data_path="location", frame=frame)

    elif t == "object.rotate_loop":
        obj = objects.get(action["object_id"])
        if obj is None:
            return
        axis = action.get("axis", "z")
        revs = float(action.get("revolutions", 1.0))
        phase = math.radians(float(action.get("phase_degrees", 0.0)))
        angle = phase + revs * 2 * math.pi * local_t
        idx = {"x": 0, "y": 1, "z": 2}[axis]
        rot = list(obj.rotation_euler)
        rot[idx] = angle
        obj.rotation_euler = rot
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)

    elif t == "object.float":
        obj = objects.get(action["object_id"])
        if obj is None:
            return
        init = (initial_locations or {}).get(action["object_id"], list(obj.location))
        amp = float(action.get("amplitude", 0.3))
        freq = float(action.get("frequency_hz", 0.5))
        axis = action.get("axis", "z")
        t_sec = local_t * beat_duration
        offset = amp * math.sin(2 * math.pi * freq * t_sec)
        new_loc = list(init)
        idx = {"x": 0, "y": 1, "z": 2}[axis]
        new_loc[idx] += offset
        obj.location = Vector(new_loc)
        obj.keyframe_insert(data_path="location", frame=frame)

    elif t == "light.pulse":
        light = lights.get(action["light_id"])
        if light is None:
            return
        base = float(action.get("base_energy", 100.0))
        peak = float(action.get("peak_energy", 500.0))
        freq = float(action.get("frequency_hz", 1.0))
        t_sec = local_t * beat_duration
        s = (math.sin(2 * math.pi * freq * t_sec) + 1) / 2
        light.data.energy = base + (peak - base) * s
        light.data.keyframe_insert(data_path="energy", frame=frame)

    elif t == "camera.move_to":
        cam = cameras.get(action["camera_id"])
        if cam is None:
            return
        cam.location = Vector(action["to"])
        cam.keyframe_insert(data_path="location", frame=frame)

    elif t == "camera.dolly":
        cam = cameras.get(action["camera_id"])
        if cam is None:
            return
        cam.location = Vector(lerp_vec(action["from"], action["to"], local_t))
        cam.keyframe_insert(data_path="location", frame=frame)

    elif t == "camera.look_at":
        pass

    elif t == "light.fade":
        light = lights.get(action["light_id"])
        if light is None:
            return
        light.data.energy = lerp(action["from"], action["to"], local_t)
        light.data.keyframe_insert(data_path="energy", frame=frame)

    elif t == "material.animate_property":
        obj = objects.get(action["object_id"])
        if obj is None:
            return
        bsdf = get_principled(obj)
        if bsdf is None:
            return
        prop = action["property"]
        v = lerp(action["from"], action["to"], local_t)
        if prop == "emission_strength" and "Emission Strength" in bsdf.inputs:
            sock = bsdf.inputs["Emission Strength"]
            sock.default_value = v
            sock.keyframe_insert(data_path="default_value", frame=frame)
        elif prop in ("base_color_r", "base_color_g", "base_color_b"):
            idx = {"base_color_r": 0, "base_color_g": 1, "base_color_b": 2}[prop]
            color = list(bsdf.inputs["Base Color"].default_value)
            color[idx] = v
            bsdf.inputs["Base Color"].default_value = color
            bsdf.inputs["Base Color"].keyframe_insert(data_path="default_value", frame=frame, index=idx)
        elif prop == "roughness":
            bsdf.inputs["Roughness"].default_value = v
            bsdf.inputs["Roughness"].keyframe_insert(data_path="default_value", frame=frame)
        elif prop == "metallic":
            bsdf.inputs["Metallic"].default_value = v
            bsdf.inputs["Metallic"].keyframe_insert(data_path="default_value", frame=frame)

    elif t == "label.show":
        if labels is None:
            return
        label = labels.get(label_key(action))
        if label is None:
            return
        if local_t * beat_duration > float(action["duration_seconds"]) + 1e-6:
            return
        place_label_for_camera(label, cameras)
        label.hide_viewport = False
        label.hide_render = False
        label.keyframe_insert(data_path="location", frame=frame)
        label.keyframe_insert(data_path="rotation_euler", frame=frame)
        label.keyframe_insert(data_path="hide_viewport", frame=frame)
        label.keyframe_insert(data_path="hide_render", frame=frame)


# ---------------------------------------------------------------------------
# World / environment
# ---------------------------------------------------------------------------

def setup_world(scene_graph: dict, repo_root: Path | None = None) -> None:
    world = bpy.data.worlds.new("AlienWorld") if not bpy.data.worlds else bpy.data.worlds[0]
    bpy.context.scene.world = world
    world.use_nodes = True
    env = scene_graph.get("environment", {})

    hdri_path = env.get("hdri_path")
    if hdri_path:
        root = repo_root or Path(__file__).resolve().parents[1]
        abs_hdr = (root / hdri_path).resolve() if not Path(hdri_path).is_absolute() else Path(hdri_path)
        if abs_hdr.exists():
            _apply_hdri_world(world, str(abs_hdr),
                              strength=float(env.get("hdri_strength", 1.0)),
                              rotation_degrees=float(env.get("hdri_rotation_degrees", 0.0)))
            return
        print(f"[setup_world] WARN hdri_path missing on disk, falling back to world_color: {abs_hdr}")

    bg = world.node_tree.nodes.get("Background")
    color = env.get("world_color", [0.01, 0.01, 0.02])
    if bg:
        bg.inputs["Color"].default_value = (*color, 1.0)
        bg.inputs["Strength"].default_value = 0.4


def _apply_hdri_world(world, hdr_abs_path: str, strength: float = 1.0, rotation_degrees: float = 0.0) -> None:
    """Wire TEX_COORD -> MAPPING -> TEX_ENVIRONMENT(image) -> BACKGROUND -> OUTPUT_WORLD."""
    nt = world.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping   = nt.nodes.new("ShaderNodeMapping")
    env_tex   = nt.nodes.new("ShaderNodeTexEnvironment")
    bg        = nt.nodes.new("ShaderNodeBackground")
    out       = nt.nodes.new("ShaderNodeOutputWorld")
    tex_coord.location = (-900, 0); mapping.location = (-700, 0)
    env_tex.location = (-400, 0); bg.location = (-100, 0); out.location = (200, 0)
    nt.links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], env_tex.inputs["Vector"])
    nt.links.new(env_tex.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    env_tex.image = bpy.data.images.load(hdr_abs_path, check_existing=True)
    bg.inputs["Strength"].default_value = strength
    if rotation_degrees:
        mapping.inputs["Rotation"].default_value[2] = math.radians(rotation_degrees)


# ---------------------------------------------------------------------------
# Render plan
# ---------------------------------------------------------------------------

def _ffmpeg_format_available() -> bool:
    try:
        enum_items = bpy.types.RenderSettings.bl_rna.properties['image_settings'].fixed_type.properties['file_format'].enum_items
    except (KeyError, AttributeError):
        return False
    valid = {i.identifier for i in enum_items}
    if "FFMPEG" not in valid:
        return False
    scene = bpy.data.scenes[0]
    try:
        prev = scene.render.image_settings.file_format
        scene.render.image_settings.file_format = 'FFMPEG'
        scene.render.image_settings.file_format = prev
        return True
    except (TypeError, ValueError):
        return False


def apply_render_plan(render_plan: dict, repo_root: Path) -> tuple[Path, str, Path | None]:
    """Returns (final_output_path, output_mode, frames_dir_if_png_seq)."""
    scene = bpy.context.scene
    requested = render_plan["engine"]
    candidates = [requested]
    fallbacks = ["BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH", "CYCLES"]
    for f in fallbacks:
        if f not in candidates:
            candidates.append(f)
    chosen = None
    for engine in candidates:
        try:
            scene.render.engine = engine
            chosen = engine
            break
        except (TypeError, ValueError) as e:
            print(f"[render_plan] Engine {engine} unavailable: {e}")
            continue
    if chosen is None:
        raise SystemExit(f"No supported render engine. Tried: {candidates}")
    print(f"[render_plan] Engine selected: {chosen} (requested {requested})")

    scene.render.resolution_x = render_plan["resolution"]["x"]
    scene.render.resolution_y = render_plan["resolution"]["y"]
    scene.render.resolution_percentage = render_plan["resolution"].get("percentage", 100)
    scene.render.fps = render_plan["fps"]

    if hasattr(scene, "eevee") and "samples" in render_plan:
        try:
            scene.eevee.taa_render_samples = render_plan["samples"]
        except AttributeError:
            pass
    if "samples" in render_plan and chosen == "CYCLES":
        scene.cycles.samples = render_plan["samples"]

    raw_out_path = Path(render_plan["output"]["path"])
    if raw_out_path.is_absolute():
        raise SystemExit(f"render_plan output.path must be relative: {render_plan['output']['path']}")
    out_path = (repo_root / raw_out_path).resolve()
    try:
        out_path.relative_to(repo_root)
    except ValueError:
        raise SystemExit(f"render_plan output.path escapes repo: {render_plan['output']['path']}")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fmt = render_plan["output"]["format"]
    if fmt == "FFMPEG_MP4":
        if _ffmpeg_format_available():
            print("[render_plan] Direct FFMPEG output enabled.")
            scene.render.image_settings.file_format = 'FFMPEG'
            scene.render.ffmpeg.format = 'MPEG4'
            scene.render.ffmpeg.codec = render_plan["output"].get("codec", "H264")
            scene.render.ffmpeg.constant_rate_factor = 'MEDIUM'
            scene.render.filepath = str(out_path)
            return out_path, "direct_ffmpeg", None
        else:
            print("[render_plan] FFMPEG format unavailable in this Blender build — falling back to PNG sequence + external mux.")
            frames_dir = out_path.parent / f"_frames_{out_path.stem}"
            if frames_dir.exists():
                for old in frames_dir.glob("*.png"):
                    try:
                        old.unlink()
                    except OSError:
                        pass
            frames_dir.mkdir(parents=True, exist_ok=True)
            scene.render.image_settings.file_format = 'PNG'
            scene.render.filepath = str(frames_dir / "frame_")
            return out_path, "png_then_mux", frames_dir
    elif fmt == "PNG_SEQUENCE":
        scene.render.image_settings.file_format = 'PNG'
        scene.render.filepath = str(out_path.with_suffix("")) + "_"
        return out_path, "png_sequence", out_path.parent
    else:
        raise SystemExit(f"Unknown output format: {fmt}")


def mux_png_to_mp4(frames_dir: Path, fps: int, codec: str, final_path: Path) -> None:
    """Mux PNG sequence in frames_dir/frame_####.png to final_path MP4 via ffmpeg."""
    ffmpeg = _find_ffmpeg()
    if ffmpeg is None:
        raise SystemExit(
            "ffmpeg not found on PATH and Blender's FFMPEG output is disabled. "
            "Install ffmpeg (winget install Gyan.FFmpeg) or use Blender build with FFMPEG."
        )
    pattern = str(frames_dir / "frame_%04d.png")
    cmd = [
        ffmpeg, "-y",
        "-framerate", str(fps),
        "-i", pattern,
        "-c:v", "libx264" if codec.upper() == "H264" else codec.lower(),
        "-pix_fmt", "yuv420p",
        "-crf", "20",
        str(final_path),
    ]
    print(f"[mux] Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        raise SystemExit(f"ffmpeg failed with code {result.returncode}")
    print(f"[mux] Wrote {final_path}")


def _find_ffmpeg() -> str | None:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    from shutil import which
    p = which("ffmpeg")
    if p:
        return p
    candidates = [
        r"C:\Program Files\Gyan\FFmpeg\bin\ffmpeg.exe",
        r"C:\ProgramData\chocolatey\bin\ffmpeg.exe",
        os.path.expandvars(r"%APPDATA%\Python\Python313\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-*.exe"),
    ]
    import glob
    for c in candidates:
        for match in glob.glob(c):
            if Path(match).exists():
                return match
    return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    example_dir = parse_example_dir()
    repo_root = Path(__file__).resolve().parents[1]

    print(f"[render_scene] Example: {example_dir}")
    scene_graph    = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    timeline       = json.loads((example_dir / "timeline.json").read_text(encoding="utf-8"))
    asset_manifest = json.loads((example_dir / "asset_manifest.json").read_text(encoding="utf-8"))
    render_plan    = json.loads((example_dir / "render_plan.json").read_text(encoding="utf-8"))
    if timeline["fps"] != render_plan["fps"]:
        raise SystemExit(f"fps mismatch: timeline={timeline['fps']} render_plan={render_plan['fps']}")

    print("[render_scene] Resetting scene")
    reset_scene()

    print("[render_scene] Building world")
    setup_world(scene_graph, repo_root)

    print("[render_scene] Building objects")
    objects = build_objects(scene_graph, asset_manifest)

    print("[render_scene] Building cameras and lights")
    cameras = build_cameras(scene_graph, objects)
    lights = build_lights(scene_graph)

    print("[render_scene] Applying render plan")
    out_path, mode, frames_dir = apply_render_plan(render_plan, repo_root)

    print("[render_scene] Baking timeline keyframes")
    bake_timeline(timeline, objects, cameras, lights)

    print(f"[render_scene] Rendering ({mode}) toward {out_path}")
    bpy.ops.render.render(animation=True)

    if mode == "png_then_mux":
        assert frames_dir is not None
        mux_png_to_mp4(
            frames_dir=frames_dir,
            fps=render_plan["fps"],
            codec=render_plan["output"].get("codec", "H264"),
            final_path=out_path,
        )

    print("[render_scene] Done.")


if __name__ == "__main__":
    main()
