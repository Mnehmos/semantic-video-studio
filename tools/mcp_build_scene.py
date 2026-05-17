"""
Build a live Blender scene from a scene_graph.json / asset_manifest.json.

Talks directly to the BlenderMCP addon socket on localhost:9876. Generates a
single Python script that clears the active scene, instantiates each declared
object via the named asset generator, stamps `svs.*` custom properties so the
scene is later inspectable, and optionally saves a .blend.

Each object creation appends an event to outputs/logs/mcp_events.jsonl.

Usage:
    python tools/mcp_build_scene.py examples/alien_rover
    python tools/mcp_build_scene.py examples/alien_rover --save-blend outputs/blends/alien_rover_m2_live.blend
    python tools/mcp_build_scene.py examples/alien_rover --no-clear
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from blender_socket import run_blender_code, BlenderSocketError  # noqa: E402
from mcp_event_log import log_event  # noqa: E402


# ---------------------------------------------------------------------------
# Blender-side runtime (executed via execute_code inside live Blender)
# ---------------------------------------------------------------------------

BLENDER_RUNTIME = r"""
import bpy, json, math, os
from mathutils import Vector

def _make_material(name, base_color, emission_color=(0,0,0), emission_strength=0.0, roughness=0.6, metallic=0.0):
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

def _gen_primitive_ground(asset):
    bpy.ops.mesh.primitive_plane_add(size=80)
    o = bpy.context.active_object
    o.data.materials.append(_make_material(f"{asset['asset_id']}_mat",
        base_color=(0.18,0.10,0.22), emission_color=(0.45,0.20,0.6), emission_strength=0.15, roughness=0.9))
    return o

def _gen_primitive_rover(asset):
    parts = []
    bpy.ops.mesh.primitive_cube_add(size=1)
    body = bpy.context.active_object
    body.scale = (0.7, 1.0, 0.25); body.location = (0,0,0.4)
    body.data.materials.append(_make_material(f"{asset['asset_id']}_body", base_color=(0.85,0.6,0.25), roughness=0.4, metallic=0.6))
    parts.append(body)
    bpy.ops.mesh.primitive_cube_add(size=1)
    cab = bpy.context.active_object
    cab.scale = (0.45,0.5,0.18); cab.location = (0,-0.1,0.75)
    cab.data.materials.append(_make_material(f"{asset['asset_id']}_cab", base_color=(0.15,0.4,0.7), emission_color=(0.2,0.5,1.0), emission_strength=0.6, roughness=0.2, metallic=0.3))
    parts.append(cab)
    wheel_mat = _make_material(f"{asset['asset_id']}_wheel", base_color=(0.05,0.05,0.05), roughness=0.85)
    for (wx,wy,wz) in [(-0.55,-0.7,0.18),(0.55,-0.7,0.18),(-0.55,0.7,0.18),(0.55,0.7,0.18)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=0.12, rotation=(0,math.radians(90),0))
        w = bpy.context.active_object
        w.location = (wx,wy,wz); w.data.materials.append(wheel_mat); parts.append(w)
    bpy.ops.object.select_all(action='DESELECT')
    for p in parts: p.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    r = bpy.context.active_object; r.location = (0,0,0)
    return r

def _gen_primitive_rover_v002(asset):
    parts = []
    bpy.ops.mesh.primitive_cube_add(size=1)
    chassis = bpy.context.active_object; chassis.scale=(0.75,1.1,0.22); chassis.location=(0,0,0.35)
    chassis.data.materials.append(_make_material(f"{asset['asset_id']}_chassis", base_color=(0.78,0.55,0.22), roughness=0.35, metallic=0.7)); parts.append(chassis)
    bpy.ops.mesh.primitive_cube_add(size=1)
    cab = bpy.context.active_object; cab.scale=(0.5,0.55,0.22); cab.location=(0,-0.08,0.78)
    cab.data.materials.append(_make_material(f"{asset['asset_id']}_cab", base_color=(0.08,0.12,0.18), roughness=0.3, metallic=0.4)); parts.append(cab)
    bpy.ops.mesh.primitive_cube_add(size=1)
    window = bpy.context.active_object; window.scale=(0.46,0.18,0.16); window.location=(0,-0.42,0.78)
    window.data.materials.append(_make_material(f"{asset['asset_id']}_window", base_color=(0.1,0.5,0.95), emission_color=(0.4,0.85,1.0), emission_strength=2.0, roughness=0.15)); parts.append(window)
    wheel_mat = _make_material(f"{asset['asset_id']}_wheel", base_color=(0.04,0.04,0.04), roughness=0.85)
    hub_mat = _make_material(f"{asset['asset_id']}_hub", base_color=(0.6,0.6,0.65), roughness=0.35, metallic=0.8)
    for (wx,wy,wz) in [(-0.6,-0.78,0.22),(0.6,-0.78,0.22),(-0.6,0.78,0.22),(0.6,0.78,0.22)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.22, depth=0.16, vertices=20, rotation=(0,math.radians(90),0))
        w = bpy.context.active_object; w.location=(wx,wy,wz); w.data.materials.append(wheel_mat); parts.append(w)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.10, depth=0.18, vertices=12, rotation=(0,math.radians(90),0))
        h = bpy.context.active_object; h.location=(wx,wy,wz); h.data.materials.append(hub_mat); parts.append(h)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.03, depth=0.9, vertices=10)
    mast = bpy.context.active_object; mast.location=(0.25,0.3,1.25); mast.data.materials.append(hub_mat); parts.append(mast)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.06, segments=10, ring_count=8)
    tip = bpy.context.active_object; tip.location=(0.25,0.3,1.72)
    tip.data.materials.append(_make_material(f"{asset['asset_id']}_tip", base_color=(1.0,0.3,0.3), emission_color=(1.0,0.4,0.4), emission_strength=4.0)); parts.append(tip)
    head_mat = _make_material(f"{asset['asset_id']}_headlight", base_color=(1.0,0.95,0.7), emission_color=(1.0,0.95,0.7), emission_strength=6.0)
    for hx in (-0.35,0.35):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.09, segments=12, ring_count=10)
        head = bpy.context.active_object; head.location=(hx,-0.85,0.45); head.data.materials.append(head_mat); parts.append(head)
    bpy.ops.object.select_all(action='DESELECT')
    for p in parts: p.select_set(True)
    bpy.context.view_layer.objects.active = chassis
    bpy.ops.object.join()
    r = bpy.context.active_object; r.location=(0,0,0)
    return r

def _gen_primitive_monolith(asset):
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.active_object; o.scale=(0.6,0.2,1.0)
    o.data.materials.append(_make_material(f"{asset['asset_id']}_mat", base_color=(0.02,0.02,0.025), emission_color=(0.55,0.20,1.0), emission_strength=0.2, roughness=0.15, metallic=0.5))
    return o

def _gen_primitive_sphere(asset):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, segments=32, ring_count=16)
    o = bpy.context.active_object; bpy.ops.object.shade_smooth()
    o.data.materials.append(_make_material(f"{asset['asset_id']}_mat", base_color=(0.9,0.85,0.7), emission_color=(1.0,0.8,0.55), emission_strength=2.5, roughness=0.6))
    return o

def _gen_primitive_greenhouse(asset):
    parts = []
    bpy.ops.mesh.primitive_cylinder_add(radius=1.4, depth=0.3, vertices=12)
    base = bpy.context.active_object; base.location = (0, 0, 0.15)
    base.data.materials.append(_make_material(f"{asset['asset_id']}_base", base_color=(0.32,0.22,0.18), roughness=0.85)); parts.append(base)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.3, segments=20, ring_count=10)
    dome = bpy.context.active_object; dome.location=(0,0,0.3); bpy.ops.object.shade_smooth(); dome.scale=(1,1,0.85)
    dome.data.materials.append(_make_material(f"{asset['asset_id']}_dome", base_color=(0.45,0.85,0.9), emission_color=(0.25,0.7,0.85), emission_strength=0.8, roughness=0.15, metallic=0.1)); parts.append(dome)
    frame_mat = _make_material(f"{asset['asset_id']}_frame", base_color=(0.85,0.85,0.9), roughness=0.3, metallic=0.7)
    for angle_deg in (0,60,120,180,240,300):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.04, depth=2.4, vertices=6, rotation=(math.radians(90),0,math.radians(angle_deg)))
        rib = bpy.context.active_object; rib.location=(0,0,0.9); rib.data.materials.append(frame_mat); parts.append(rib)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.18, segments=10, ring_count=8)
    beacon = bpy.context.active_object; beacon.location=(0,0,1.45)
    beacon.data.materials.append(_make_material(f"{asset['asset_id']}_beacon", base_color=(1.0,0.4,0.3), emission_color=(1.0,0.5,0.3), emission_strength=5.0)); parts.append(beacon)
    bpy.ops.object.select_all(action='DESELECT')
    for p in parts: p.select_set(True)
    bpy.context.view_layer.objects.active = base
    bpy.ops.object.join()
    g = bpy.context.active_object; g.location=(0,0,0)
    return g

def _gen_primitive_drone(asset):
    parts = []
    bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=0.08, vertices=6)
    body = bpy.context.active_object
    body.data.materials.append(_make_material(f"{asset['asset_id']}_body", base_color=(0.18,0.2,0.25), roughness=0.4, metallic=0.6)); parts.append(body)
    arm_mat = _make_material(f"{asset['asset_id']}_arm", base_color=(0.45,0.45,0.5), roughness=0.45, metallic=0.5)
    rotor_mat = _make_material(f"{asset['asset_id']}_rotor", base_color=(0.1,0.1,0.12), roughness=0.7)
    for (dx,dy) in [(0.22,0.22),(-0.22,0.22),(0.22,-0.22),(-0.22,-0.22)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.022, depth=0.3, vertices=6)
        arm = bpy.context.active_object; arm.rotation_euler=(math.radians(90),0,math.atan2(dy,dx)); arm.location=(dx*0.5,dy*0.5,0.02); arm.data.materials.append(arm_mat); parts.append(arm)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.13, depth=0.02, vertices=12)
        rotor = bpy.context.active_object; rotor.location=(dx,dy,0.06); rotor.data.materials.append(rotor_mat); parts.append(rotor)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.05, segments=10, ring_count=6)
    nav = bpy.context.active_object; nav.location=(0,0,-0.07)
    nav.data.materials.append(_make_material(f"{asset['asset_id']}_nav", base_color=(0.2,1.0,0.4), emission_color=(0.2,1.0,0.4), emission_strength=8.0)); parts.append(nav)
    bpy.ops.object.select_all(action='DESELECT')
    for p in parts: p.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    d = bpy.context.active_object; d.location=(0,0,0)
    return d

def _gen_primitive_mars_terrain(asset):
    bpy.ops.mesh.primitive_plane_add(size=80)
    o = bpy.context.active_object
    o.data.materials.append(_make_material(f"{asset['asset_id']}_mat", base_color=(0.55,0.20,0.12), emission_color=(0.65,0.18,0.08), emission_strength=0.12, roughness=0.95))
    return o

def _join_named(parts, active):
    bpy.ops.object.select_all(action='DESELECT')
    for p in parts: p.select_set(True)
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    o = bpy.context.active_object; o.location=(0,0,0)
    return o

def _gen_primitive_crystal_tree(asset):
    parts = []
    base_mat = _make_material(f"{asset['asset_id']}_base", base_color=(0.15,0.12,0.18), roughness=0.85)
    cm = _make_material(f"{asset['asset_id']}_crystal", base_color=(0.55,0.85,0.95), emission_color=(0.45,0.85,1.0), emission_strength=4.0, roughness=0.1)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.35, depth=0.15, vertices=6); b=bpy.context.active_object; b.location=(0,0,0.075); b.data.materials.append(base_mat); parts.append(b)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=2.0, vertices=6); t=bpy.context.active_object; t.location=(0,0,1.15); t.data.materials.append(cm); parts.append(t)
    for (dx,dy,sz,dz) in [(0.12,0,0.7,1.7),(-0.10,0.05,0.55,1.45),(0.03,-0.13,0.5,1.85)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.07, depth=sz, vertices=6, rotation=(math.radians(20),0,math.radians(45))); br=bpy.context.active_object; br.location=(dx,dy,dz); br.data.materials.append(cm); parts.append(br)
    return _join_named(parts, parts[0])

def _gen_primitive_crystal_forest(asset):
    parts = []
    bm = _make_material(f"{asset['asset_id']}_ground", base_color=(0.12,0.10,0.18), emission_color=(0.2,0.15,0.35), emission_strength=0.25, roughness=0.85)
    cm = _make_material(f"{asset['asset_id']}_crystal", base_color=(0.55,0.85,0.95), emission_color=(0.45,0.85,1.0), emission_strength=4.5, roughness=0.1)
    bpy.ops.mesh.primitive_plane_add(size=8); g=bpy.context.active_object; g.data.materials.append(bm); parts.append(g)
    positions=[(-2.2,-1.5,0),(1.8,-1.0,0),(-0.5,1.7,0),(2.4,1.6,0),(-2.6,1.2,0),(0.6,-2.1,0)]
    heights=[1.6,2.4,1.2,1.9,2.1,1.4]
    for (x,y,z),h in zip(positions,heights):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=h, vertices=6); c=bpy.context.active_object; c.location=(x,y,z+h/2); c.data.materials.append(cm); parts.append(c)
    return _join_named(parts, parts[0])

def _gen_primitive_orbital_station(asset):
    parts = []
    hm = _make_material(f"{asset['asset_id']}_hull", base_color=(0.65,0.68,0.72), roughness=0.3, metallic=0.8)
    wm = _make_material(f"{asset['asset_id']}_windows", base_color=(0.2,0.6,1.0), emission_color=(0.3,0.7,1.0), emission_strength=3.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.6, depth=1.2, vertices=16, rotation=(math.radians(90),0,0)); co=bpy.context.active_object; co.data.materials.append(hm); parts.append(co)
    bpy.ops.mesh.primitive_torus_add(major_radius=1.6, minor_radius=0.15, major_segments=20, minor_segments=8); r=bpy.context.active_object; r.data.materials.append(hm); parts.append(r)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.35, segments=12, ring_count=8); n=bpy.context.active_object; n.location=(0,0.85,0); n.data.materials.append(wm); parts.append(n)
    for (sx,sy) in [(-1.4,0),(1.4,0)]:
        bpy.ops.mesh.primitive_cube_add(size=1); sp=bpy.context.active_object; sp.scale=(0.18,0.18,0.04); sp.location=(sx,sy,0); sp.data.materials.append(hm); parts.append(sp)
    return _join_named(parts, parts[0])

def _gen_primitive_solar_panel(asset):
    parts = []
    fm = _make_material(f"{asset['asset_id']}_frame", base_color=(0.65,0.65,0.7), roughness=0.3, metallic=0.8)
    pm = _make_material(f"{asset['asset_id']}_panel", base_color=(0.05,0.15,0.35), emission_color=(0.1,0.4,0.9), emission_strength=2.0, roughness=0.2, metallic=0.4)
    bpy.ops.mesh.primitive_cube_add(size=1); p=bpy.context.active_object; p.scale=(1.2,0.6,0.03); p.location=(0,0,0); p.data.materials.append(pm); parts.append(p)
    for (dx,dy) in [(-1.18,0),(1.18,0)]:
        bpy.ops.mesh.primitive_cube_add(size=1); ra=bpy.context.active_object; ra.scale=(0.04,0.6,0.045); ra.location=(dx,dy,0); ra.data.materials.append(fm); parts.append(ra)
    return _join_named(parts, parts[0])

def _gen_primitive_research_base(asset):
    parts = []
    hm = _make_material(f"{asset['asset_id']}_hull", base_color=(0.55,0.6,0.65), roughness=0.35, metallic=0.5)
    dm = _make_material(f"{asset['asset_id']}_dome", base_color=(0.2,0.55,0.8), emission_color=(0.2,0.6,0.95), emission_strength=1.4, roughness=0.15)
    lm = _make_material(f"{asset['asset_id']}_strip", base_color=(0.95,0.95,0.85), emission_color=(0.95,0.95,0.7), emission_strength=8.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=1.6, depth=0.4, vertices=16); b=bpy.context.active_object; b.location=(0,0,0.2); b.data.materials.append(hm); parts.append(b)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.3, segments=20, ring_count=10); d=bpy.context.active_object; d.location=(0,0,0.4); d.scale=(1.0,1.0,0.6); bpy.ops.object.shade_smooth(); d.data.materials.append(dm); parts.append(d)
    for i in range(6):
        a=i*math.pi/3; bpy.ops.mesh.primitive_cube_add(size=1); s=bpy.context.active_object; s.scale=(0.6,0.05,0.05); s.location=(1.45*math.cos(a),1.45*math.sin(a),0.42); s.rotation_euler=(0,0,a); s.data.materials.append(lm); parts.append(s)
    return _join_named(parts, parts[0])

def _gen_primitive_submersible_drone(asset):
    parts = []
    hm = _make_material(f"{asset['asset_id']}_hull", base_color=(0.18,0.32,0.38), roughness=0.45, metallic=0.6)
    gm = _make_material(f"{asset['asset_id']}_dome", base_color=(0.2,0.7,0.95), emission_color=(0.4,0.85,1.0), emission_strength=3.0, roughness=0.15)
    lm = _make_material(f"{asset['asset_id']}_headlight", base_color=(1.0,0.95,0.7), emission_color=(1.0,0.95,0.7), emission_strength=10.0)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.35, segments=14, ring_count=8); b=bpy.context.active_object; b.scale=(1.6,1.0,0.7); bpy.ops.object.shade_smooth(); b.data.materials.append(hm); parts.append(b)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.18, segments=12, ring_count=8); c=bpy.context.active_object; c.location=(-0.18,0,0.18); c.scale=(1.0,1.2,0.7); bpy.ops.object.shade_smooth(); c.data.materials.append(gm); parts.append(c)
    for sx in (-0.55, 0.55):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.07, segments=8, ring_count=6); hd=bpy.context.active_object; hd.location=(sx,-0.32,-0.05); hd.data.materials.append(lm); parts.append(hd)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.12, depth=0.06, vertices=8); pr=bpy.context.active_object; pr.location=(0.55,0,0); pr.data.materials.append(hm); parts.append(pr)
    return _join_named(parts, parts[0])

def _gen_primitive_floating_castle(asset):
    parts = []
    sm = _make_material(f"{asset['asset_id']}_stone", base_color=(0.55,0.50,0.55), roughness=0.85)
    spm = _make_material(f"{asset['asset_id']}_spire", base_color=(0.4,0.30,0.45), emission_color=(0.55,0.40,0.85), emission_strength=0.6, roughness=0.6)
    wm = _make_material(f"{asset['asset_id']}_window", base_color=(1.0,0.85,0.5), emission_color=(1.0,0.85,0.5), emission_strength=6.0)
    bpy.ops.mesh.primitive_cube_add(size=1); b=bpy.context.active_object; b.scale=(1.4,1.4,0.45); b.location=(0,0,0.225); b.data.materials.append(sm); parts.append(b)
    bpy.ops.mesh.primitive_cube_add(size=1); m=bpy.context.active_object; m.scale=(1.0,1.0,0.9); m.location=(0,0,0.95); m.data.materials.append(sm); parts.append(m)
    for (sx,sy) in [(-0.55,-0.55),(-0.55,0.55),(0.55,-0.55),(0.55,0.55)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=1.8, vertices=8); to=bpy.context.active_object; to.location=(sx,sy,1.4); to.data.materials.append(sm); parts.append(to)
        bpy.ops.mesh.primitive_cone_add(radius1=0.22, depth=0.5, vertices=8); cap=bpy.context.active_object; cap.location=(sx,sy,2.55); cap.data.materials.append(spm); parts.append(cap)
    for (wx,wy,wz) in [(0,-1.0,1.0),(1.0,0,1.0),(-1.0,0,1.0)]:
        bpy.ops.mesh.primitive_cube_add(size=1); w=bpy.context.active_object; w.scale=(0.12,0.12,0.2); w.location=(wx,wy,wz); w.data.materials.append(wm); parts.append(w)
    return _join_named(parts, parts[0])

def _gen_primitive_storm_clouds(asset):
    parts = []
    cm = _make_material(f"{asset['asset_id']}_cloud", base_color=(0.18,0.18,0.22), roughness=0.95)
    em = _make_material(f"{asset['asset_id']}_edge", base_color=(0.30,0.30,0.38), emission_color=(0.6,0.55,0.85), emission_strength=0.4, roughness=0.95)
    for (px,py,sxy,sz,z,mt) in [(0,0,8.0,0.6,-2.0,cm),(-3,2,3.0,0.35,-1.4,em),(3,-2,3.5,0.45,-1.6,em),(-2,-3,2.5,0.25,-1.2,em)]:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, segments=14, ring_count=8); c=bpy.context.active_object; c.scale=(sxy,sxy,sz); c.location=(px,py,z); bpy.ops.object.shade_smooth(); c.data.materials.append(mt); parts.append(c)
    return _join_named(parts, parts[0])

def _gen_primitive_lightning(asset):
    parts = []
    bm = _make_material(f"{asset['asset_id']}_bolt", base_color=(1.0,1.0,1.0), emission_color=(0.85,0.85,1.0), emission_strength=20.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.06, depth=6.0, vertices=6); bo=bpy.context.active_object; bo.data.materials.append(bm); parts.append(bo)
    for (oz,dx) in [(1.5,0.3),(-0.8,-0.25)]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.04, depth=0.8, vertices=6, rotation=(0,math.radians(25),0)); b=bpy.context.active_object; b.location=(dx,0,oz); b.data.materials.append(bm); parts.append(b)
    return _join_named(parts, parts[0])

def _gen_primitive_planet(asset):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=2.5, segments=36, ring_count=18); o=bpy.context.active_object; bpy.ops.object.shade_smooth()
    o.data.materials.append(_make_material(f"{asset['asset_id']}_mat", base_color=(0.65,0.30,0.20), emission_color=(0.85,0.35,0.20), emission_strength=0.7, roughness=0.85))
    return o

def _gen_load_normalized_blend(asset):
    paths = asset.get("paths", {}) or {}
    p = paths.get("normalized_blend")
    if not p:
        raise RuntimeError(f"load_normalized_blend: missing paths.normalized_blend for {asset.get('asset_id')}")
    if not os.path.exists(p):
        raise RuntimeError(f"load_normalized_blend: missing on disk: {p}")
    with bpy.data.libraries.load(p, link=False) as (src, dst):
        cands = list(src.objects)
        dst.objects = ["asset_root"] if "asset_root" in cands else (cands[:1] if cands else [])
    appended = [o for o in dst.objects if o is not None]
    if not appended:
        raise RuntimeError(f"load_normalized_blend: no objects in {p}")
    obj = appended[0]
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    return obj

GENERATORS = {
    "primitive_ground":            _gen_primitive_ground,
    "primitive_rover":             _gen_primitive_rover,
    "primitive_rover_v002":        _gen_primitive_rover_v002,
    "primitive_monolith":          _gen_primitive_monolith,
    "primitive_sphere":            _gen_primitive_sphere,
    "primitive_greenhouse":        _gen_primitive_greenhouse,
    "primitive_drone":             _gen_primitive_drone,
    "primitive_mars_terrain":      _gen_primitive_mars_terrain,
    "primitive_crystal_tree":      _gen_primitive_crystal_tree,
    "primitive_crystal_forest":    _gen_primitive_crystal_forest,
    "primitive_orbital_station":   _gen_primitive_orbital_station,
    "primitive_solar_panel":       _gen_primitive_solar_panel,
    "primitive_research_base":     _gen_primitive_research_base,
    "primitive_submersible_drone": _gen_primitive_submersible_drone,
    "primitive_floating_castle":   _gen_primitive_floating_castle,
    "primitive_storm_clouds":      _gen_primitive_storm_clouds,
    "primitive_lightning":         _gen_primitive_lightning,
    "primitive_planet":            _gen_primitive_planet,
    "load_normalized_blend":       _gen_load_normalized_blend,
}

def _stamp(o, props):
    for k, v in props.items():
        o[k] = v

def _clear_scene():
    for collection_iter in (bpy.data.objects, bpy.data.meshes, bpy.data.materials,
                            bpy.data.lights, bpy.data.cameras, bpy.data.curves):
        for item in list(collection_iter):
            collection_iter.remove(item)

def build_scene(scene_graph, asset_manifest, source_state_hash, do_clear):
    if do_clear:
        _clear_scene()

    asset_by_id = {a["asset_id"]: a for a in asset_manifest["assets"]}
    scene_id = scene_graph["scene_id"]
    created = []

    for spec in scene_graph["objects"]:
        asset = asset_by_id[spec["asset_id"]]
        gen = GENERATORS.get(asset["generator"])
        if gen is None:
            raise RuntimeError(f"Unknown generator: {asset['generator']}")
        o = gen(asset)
        o.name = spec["object_id"]
        t = spec["transform"]
        o.location = Vector(t["location"])
        o.rotation_euler = Vector(t["rotation"])
        o.scale = Vector(t["scale"])
        interface = {"anchors": asset.get("anchors", {}), "capabilities": asset.get("capabilities", [])}
        _stamp(o, {
            "svs.object_id": spec["object_id"],
            "svs.asset_id": spec["asset_id"],
            "svs.asset_version": asset.get("version", 1),
            "svs.scene_id": scene_id,
            "svs.source_state_hash": source_state_hash,
            "svs.interface": json.dumps(interface),
            "svs.kind": "object",
        })
        created.append(("object", spec["object_id"]))

    for spec in scene_graph["cameras"]:
        bpy.ops.object.camera_add(location=Vector(spec["location"]))
        cam = bpy.context.active_object
        cam.name = spec["camera_id"]
        cam.data.lens = spec["lens_mm"]
        _stamp(cam, {
            "svs.object_id": spec["camera_id"],
            "svs.scene_id": scene_id,
            "svs.source_state_hash": source_state_hash,
            "svs.kind": "camera",
            "svs.lens_mm": spec["lens_mm"],
        })
        if "look_at" in spec:
            cam["svs.look_at"] = spec["look_at"]
        created.append(("camera", spec["camera_id"]))
    if scene_graph["cameras"]:
        bpy.context.scene.camera = bpy.data.objects[scene_graph["cameras"][0]["camera_id"]]

    for spec in scene_graph["lights"]:
        bpy.ops.object.light_add(type=spec["type"].upper(), location=Vector(spec["location"]))
        light = bpy.context.active_object
        light.name = spec["light_id"]
        if "energy" in spec:
            light.data.energy = spec["energy"]
        if "color" in spec:
            light.data.color = tuple(spec["color"])
        _stamp(light, {
            "svs.object_id": spec["light_id"],
            "svs.scene_id": scene_id,
            "svs.source_state_hash": source_state_hash,
            "svs.kind": "light",
            "svs.light_type": spec["type"],
        })
        created.append(("light", spec["light_id"]))

    env = scene_graph.get("environment", {})
    world = bpy.data.worlds.get("World") or bpy.data.worlds.new("SVS_World")
    bpy.context.scene.world = world
    world.use_nodes = True

    hdri_path = env.get("hdri_path")
    if hdri_path and os.path.exists(hdri_path):
        nt = world.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        mapping   = nt.nodes.new("ShaderNodeMapping")
        env_tex   = nt.nodes.new("ShaderNodeTexEnvironment")
        bg_node   = nt.nodes.new("ShaderNodeBackground")
        out_node  = nt.nodes.new("ShaderNodeOutputWorld")
        nt.links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], env_tex.inputs["Vector"])
        nt.links.new(env_tex.outputs["Color"], bg_node.inputs["Color"])
        nt.links.new(bg_node.outputs["Background"], out_node.inputs["Surface"])
        env_tex.image = bpy.data.images.load(hdri_path, check_existing=True)
        bg_node.inputs["Strength"].default_value = float(env.get("hdri_strength", 1.0))
        rot = float(env.get("hdri_rotation_degrees", 0.0))
        if rot:
            mapping.inputs["Rotation"].default_value[2] = math.radians(rot)
    else:
        bg = world.node_tree.nodes.get("Background")
        if bg:
            color = env.get("world_color", [0.01, 0.01, 0.02])
            bg.inputs["Color"].default_value = (*color, 1.0)
            bg.inputs["Strength"].default_value = 0.4

    return created
"""


# ---------------------------------------------------------------------------
# Host-side orchestrator
# ---------------------------------------------------------------------------

def _source_state_hash(scene_graph: dict) -> str:
    canonical = json.dumps(scene_graph, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def build(example_dir: Path, save_blend: Path | None, do_clear: bool) -> dict:
    scene_graph = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    asset_manifest = json.loads((example_dir / "asset_manifest.json").read_text(encoding="utf-8"))
    state_hash = _source_state_hash(scene_graph)

    # Resolve repo-relative HDRI path to absolute so the Blender-side runtime can find it.
    env = scene_graph.get("environment") or {}
    hdri_rel = env.get("hdri_path")
    if hdri_rel and not Path(hdri_rel).is_absolute():
        env["hdri_path"] = str((REPO_ROOT / hdri_rel).resolve())
        scene_graph["environment"] = env

    # Resolve repo-relative paths.normalized_blend on every asset record too.
    for a in asset_manifest.get("assets", []):
        paths = a.get("paths") or {}
        nb = paths.get("normalized_blend")
        if nb and not Path(nb).is_absolute():
            paths["normalized_blend"] = str((REPO_ROOT / nb).resolve())
            a["paths"] = paths

    invocation = f"""
import json
{BLENDER_RUNTIME}

_scene_graph = json.loads({json.dumps(json.dumps(scene_graph))})
_asset_manifest = json.loads({json.dumps(json.dumps(asset_manifest))})
_created = build_scene(_scene_graph, _asset_manifest, {json.dumps(state_hash)}, {repr(do_clear)})
print(json.dumps({{"created": [list(t) for t in _created], "scene_id": _scene_graph["scene_id"]}}))
"""

    last_line_payload = run_blender_code(invocation).strip().splitlines()[-1]
    summary = json.loads(last_line_payload)

    for kind, name in summary["created"]:
        log_event(
            "mcp_scene_mutation",
            operation="create",
            target=name,
            target_kind=kind,
            scene_id=summary["scene_id"],
            source_state_hash=state_hash,
            example=str(example_dir.relative_to(REPO_ROOT)).replace("\\", "/"),
        )

    if save_blend is not None:
        save_blend.parent.mkdir(parents=True, exist_ok=True)
        save_blend_abs = str(save_blend.resolve()).replace("\\", "\\\\")
        save_script = f"""
import bpy
bpy.ops.wm.save_as_mainfile(filepath="{save_blend_abs}", check_existing=False)
print("SAVED:", "{save_blend_abs}")
"""
        out = run_blender_code(save_script).strip()
        print(f"[build] {out}")

    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Build a live Blender scene from JSON state via the BlenderMCP addon socket.")
    ap.add_argument("example_dir")
    ap.add_argument("--save-blend", help="Path to save .blend (e.g. outputs/blends/alien_rover_m2_live.blend)")
    ap.add_argument("--no-clear", action="store_true", help="Skip the default scene-clear step.")
    args = ap.parse_args()

    example_dir = Path(args.example_dir).resolve()
    if not example_dir.is_dir():
        print(f"Not a directory: {example_dir}", file=sys.stderr)
        return 2

    save_blend = Path(args.save_blend).resolve() if args.save_blend else None

    try:
        summary = build(example_dir, save_blend, do_clear=(not args.no_clear))
    except BlenderSocketError as e:
        print(f"[build] FAIL: {e}", file=sys.stderr)
        return 1

    print(f"[build] OK — scene_id={summary['scene_id']}, objects+cameras+lights created: {len(summary['created'])}")
    if save_blend:
        print(f"[build] .blend saved: {save_blend}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
