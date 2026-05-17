"""
Compile a ProductionBrief into the four durable state files + a StatePack
envelope. Registry-driven (M6): for each brief entity we emit an
AssetRequest, run the matcher against the backlot, and either reuse the
matched asset or forge a procedural proxy. The asset_manifest written into
the example dir is a registry subset (the records used by this pack), so
the example stays self-contained for downstream render/build tools.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry, find_by_id  # noqa: E402
from asset_match import match as asset_match  # noqa: E402
from asset_forge import forge as asset_forge  # noqa: E402
from mcp_event_log import log_event  # noqa: E402


SKY_PRESETS = {
    "violet": [0.05, 0.02, 0.12],
    "blue":   [0.02, 0.04, 0.12],
    "purple": [0.04, 0.02, 0.10],
}


def _sky_color_for(entity: dict) -> list[float]:
    desc = entity.get("description", "").lower()
    for key, rgb in SKY_PRESETS.items():
        if key in desc:
            return rgb
    return [0.02, 0.02, 0.06]


def _drone_positions(count: int, center_xy: tuple[float, float], radius: float, z: float) -> list[list[float]]:
    out = []
    for i in range(count):
        angle = (i / count) * 2 * math.pi
        out.append([round(center_xy[0] + radius * math.cos(angle), 4),
                    round(center_xy[1] + radius * math.sin(angle), 4),
                    z])
    return out


# entity.type -> required interfaces / capabilities for the resulting AssetRequest
TYPE_REQUIREMENTS = {
    "structure.greenhouse":      {"interfaces": ["structure.greenhouse.v1"],      "capabilities": ["scale.grow"]},
    "vehicle.drone":             {"interfaces": ["vehicle.drone.v1"],             "capabilities": ["orbit", "hover"]},
    "vehicle.rover":             {"interfaces": ["vehicle.rover.v1"],             "capabilities": ["move.forward"]},
    "structure.monolith":        {"interfaces": ["structure.monolith.v1"],        "capabilities": ["glow"]},
    "celestial.moon":            {"interfaces": ["celestial.moon.v1"],            "capabilities": ["glow"]},
    "celestial.planet":          {"interfaces": ["celestial.planet.v1"],          "capabilities": ["glow"]},
    "environment.terrain":       {"interfaces": ["environment.terrain.v1"],       "capabilities": ["environment.ground"]},
    "environment.sky":           {"interfaces": ["environment.sky.v1"],           "capabilities": ["environment.sky"]},
    "environment.crystal_forest":{"interfaces": ["environment.crystal_forest.v1"],"capabilities": ["glow"]},
    "structure.crystal_tree":    {"interfaces": ["structure.crystal_tree.v1"],    "capabilities": ["scale.grow"]},
    "structure.orbital_station": {"interfaces": ["structure.orbital_station.v1"], "capabilities": ["glow"]},
    "component.solar_panel":     {"interfaces": ["component.solar_panel.v1"],     "capabilities": ["glow"]},
    "structure.research_base":   {"interfaces": ["structure.research_base.v1"],   "capabilities": ["glow"]},
    "vehicle.submersible_drone": {"interfaces": ["vehicle.submersible_drone.v1"], "capabilities": ["orbit", "hover"]},
    "structure.floating_castle": {"interfaces": ["structure.floating_castle.v1"], "capabilities": ["float"]},
    "environment.storm_clouds":  {"interfaces": ["environment.storm_clouds.v1"],  "capabilities": ["environment.weather"]},
    "effect.lightning":          {"interfaces": ["effect.lightning.v1"],          "capabilities": ["flash", "glow"]},
}


def _build_request(entity: dict, style_tags: list[str], state_pack_id: str, index: int) -> dict:
    req = TYPE_REQUIREMENTS.get(entity["type"], {"interfaces": [], "capabilities": []})
    return {
        "request_id": f"asset_req_{state_pack_id}_{entity['entity_id']}_{index:03d}",
        "type": entity["type"],
        "description": entity.get("description", ""),
        "style_tags": style_tags,
        "required_interfaces": req["interfaces"],
        "required_capabilities": req["capabilities"],
        "preferred_source_method": "reuse_or_procedural",
    }


def _resolve_asset_for_entity(entity: dict, style_tags: list[str], state_pack_id: str, index: int,
                              registry: dict, state_pack_id_for_log: str) -> dict:
    """Run match → optionally forge → return the AssetRecord used for this entity."""
    request = _build_request(entity, style_tags, state_pack_id, index)
    log_event("asset_request_created", actor="brief_to_state_pack",
              request_id=request["request_id"], type=request["type"],
              state_pack_id=state_pack_id_for_log)

    result = asset_match(request, registry)
    log_event("asset_match_completed", actor="brief_to_state_pack",
              request_id=request["request_id"], status=result["status"],
              selected_asset_id=result.get("selected_asset_id"), score=result.get("score"),
              state_pack_id=state_pack_id_for_log)

    if result["status"] == "matched":
        record = find_by_id(registry, result["selected_asset_id"])
        log_event("asset_reused", actor="brief_to_state_pack",
                  request_id=request["request_id"],
                  selected_asset_id=record["asset_id"], score=result["score"],
                  state_pack_id=state_pack_id_for_log)
        return record

    if result["status"] == "needs_forge":
        record = asset_forge(request)
        # forge already logs asset_forged + asset_registered
        registry["assets"].append(record)  # update in-memory registry view
        return record

    raise SystemExit(f"[state-pack] asset_match returned status {result['status']!r} for entity {entity['entity_id']}")


def _record_to_manifest_entry(record: dict) -> dict:
    """Project an AssetRecord into the asset_manifest.schema shape."""
    entry = {
        "asset_id": record["asset_id"],
        "type": record["type"],
        "version": record["version"],
        "source_method": record["source_method"],
        "generator": record["generator"],
    }
    if record.get("dimensions"):
        entry["dimensions"] = record["dimensions"]
    entry["anchors"] = record["anchors"]
    entry["capabilities"] = record["capabilities"]
    paths = record.get("paths") or {}
    forwarded = {k: v for k, v in paths.items()
                 if k in ("normalized_blend", "environment", "blend", "preview", "raw")}
    if forwarded:
        entry["paths"] = forwarded
    return entry


def compile_state_pack(brief: dict, example_dir: Path, state_pack_id: str) -> dict:
    duration = float(brief["duration_seconds"])
    scene_id = f"{state_pack_id}_scene"

    registry = load_registry()
    style_tags = []
    if brief.get("style", {}).get("visual_style"):
        style_tags.append(brief["style"]["visual_style"])
    if brief.get("style", {}).get("mood"):
        style_tags.append(brief["style"]["mood"])

    resolved: dict[str, dict] = {}  # entity_id -> AssetRecord
    sky_color: list[float] | None = None

    for i, entity in enumerate(brief["entities"]):
        record = _resolve_asset_for_entity(entity, style_tags, state_pack_id, i, registry, state_pack_id)
        resolved[entity["entity_id"]] = record
        if entity["type"] == "environment.sky":
            sky_color = _sky_color_for(entity)

    objects: list[dict] = []
    assets_used: dict[str, dict] = {}

    for entity in brief["entities"]:
        record = resolved[entity["entity_id"]]
        assets_used[record["asset_id"]] = record
        etype = entity["type"]
        if etype == "environment.sky":
            continue
        count = entity.get("count", 1)
        if etype == "vehicle.drone" and count > 1:
            positions = _drone_positions(count, center_xy=(0.0, 0.0), radius=3.0, z=1.4)
            for i, pos in enumerate(positions, start=1):
                objects.append({"object_id": f"drone_{i:03d}", "asset_id": record["asset_id"],
                                "transform": {"location": pos, "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "vehicle.submersible_drone" and count > 1:
            positions = _drone_positions(count, center_xy=(0.0, 0.0), radius=3.5, z=1.6)
            for i, pos in enumerate(positions, start=1):
                objects.append({"object_id": f"submersible_drone_{i:03d}", "asset_id": record["asset_id"],
                                "transform": {"location": pos, "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "component.solar_panel" and count > 1:
            for i in range(1, count + 1):
                side = -1 if i % 2 else 1
                objects.append({"object_id": f"solar_panel_{i:03d}", "asset_id": record["asset_id"],
                                "transform": {"location": [side * 2.4, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "structure.greenhouse":
            objects.append({"object_id": "greenhouse_001", "asset_id": record["asset_id"],
                            "transform": {"location": [0, 0, 0], "rotation": [0, 0, 0], "scale": [0.05, 0.05, 0.05]}})
        elif etype == "vehicle.rover":
            objects.append({"object_id": "rover_001", "asset_id": record["asset_id"],
                            "transform": {"location": [-4, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "structure.monolith":
            objects.append({"object_id": "monolith_001", "asset_id": record["asset_id"],
                            "transform": {"location": [4, 0, 1.5], "rotation": [0, 0, 0], "scale": [1, 1, 3]}})
        elif etype == "environment.terrain":
            objects.append({"object_id": "mars_terrain_001", "asset_id": record["asset_id"],
                            "transform": {"location": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "celestial.moon":
            objects.append({"object_id": entity["entity_id"], "asset_id": record["asset_id"],
                            "transform": {"location": [3, -8, 6], "rotation": [0, 0, 0], "scale": [1.2, 1.2, 1.2]}})
        elif etype == "celestial.planet":
            objects.append({"object_id": "red_planet_001", "asset_id": record["asset_id"],
                            "transform": {"location": [0, -14, -2], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "environment.crystal_forest":
            objects.append({"object_id": "crystal_forest_001", "asset_id": record["asset_id"],
                            "transform": {"location": [0, 0, 0], "rotation": [0, 0, 0], "scale": [0.1, 0.1, 0.1]}})
        elif etype == "structure.orbital_station":
            objects.append({"object_id": "orbital_station_001", "asset_id": record["asset_id"],
                            "transform": {"location": [0, 0, 3], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "component.solar_panel":
            objects.append({"object_id": "solar_panel_001", "asset_id": record["asset_id"],
                            "transform": {"location": [2.4, 0, 3], "rotation": [0, -1.5, 0], "scale": [1, 1, 1]}})
        elif etype == "structure.research_base":
            objects.append({"object_id": "research_base_001", "asset_id": record["asset_id"],
                            "transform": {"location": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "structure.floating_castle":
            objects.append({"object_id": "floating_castle_001", "asset_id": record["asset_id"],
                            "transform": {"location": [0, 0, 5], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "environment.storm_clouds":
            objects.append({"object_id": "storm_clouds_001", "asset_id": record["asset_id"],
                            "transform": {"location": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        elif etype == "effect.lightning":
            objects.append({"object_id": "lightning_001", "asset_id": record["asset_id"],
                            "transform": {"location": [-6, 4, 1], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})
        else:
            objects.append({"object_id": entity["entity_id"], "asset_id": record["asset_id"],
                            "transform": {"location": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]}})

    object_ids = {o["object_id"] for o in objects}
    hero_candidates = [
        "greenhouse_001", "rover_001", "monolith_001",
        "orbital_station_001", "research_base_001", "floating_castle_001",
        "crystal_forest_001",
    ]
    hero_id = next((h for h in hero_candidates if h in object_ids), (objects[0]["object_id"] if objects else "main_object"))

    cameras = [{
        "camera_id": "main_camera",
        "location": [8, -8, 4],
        "look_at": hero_id,
        "lens_mm": 40,
    }]
    lights = [
        {"light_id": "key_light", "type": "area", "location": [4, -4, 6], "energy": 600, "color": [1.0, 0.85, 0.7]},
        {"light_id": "rim_light", "type": "sun",  "location": [-6, 6, 8], "energy": 1.5, "color": [0.7, 0.6, 1.0]},
    ]

    pulse_motion = next((m for m in brief.get("motion", []) if m["action"] == "pulse"), None)
    if pulse_motion:
        lights.append({"light_id": "pulse_light", "type": "point", "location": [0, 0, 1.5], "energy": 200, "color": [0.7, 0.95, 1.0]})
    flash_motion = next((m for m in brief.get("motion", []) if m["action"] == "flash"), None)
    if flash_motion:
        lights.append({"light_id": "flash_light", "type": "point", "location": [-5, 4, 3], "energy": 50, "color": [0.85, 0.85, 1.0]})

    scene_graph = {
        "scene_id": scene_id,
        "duration_seconds": duration,
        "environment": {"type": "violet_sky" if sky_color is not None else "neutral",
                        "world_color": sky_color or [0.02, 0.02, 0.06]},
        "objects": objects,
        "cameras": cameras,
        "lights": lights,
    }

    asset_manifest = {"assets": [_record_to_manifest_entry(r) for _, r in sorted(assets_used.items())]}

    imported_sources = {"external_mesh", "imported_glb", "imported_fbx", "manual_import",
                        "hyper3d_rodin", "sketchfab", "polyhaven_model"}
    for asset_id, record in sorted(assets_used.items()):
        if record.get("source_method") in imported_sources:
            log_event("external_asset_used_in_state_pack", actor="brief_to_state_pack",
                      asset_id=asset_id, state_pack_id=state_pack_id,
                      source_method=record["source_method"], type=record["type"])

    timeline_id = f"{state_pack_id}_timeline"
    beats: list[dict] = []

    main_actions = [
        {"type": "camera.look_at", "camera_id": "main_camera", "target_object_id": hero_id},
        {"type": "camera.dolly", "camera_id": "main_camera",
         "from": [8, -8, 4], "to": [3.5, -3.5, 2.0], "look_at": hero_id},
    ]
    drone_object_ids = sorted(o["object_id"] for o in objects if o["object_id"].startswith("drone_"))
    for i, did in enumerate(drone_object_ids):
        phase = (i / max(1, len(drone_object_ids))) * 360.0
        main_actions.append({
            "type": "object.orbit", "object_id": did,
            "center": [0, 0, 1.4], "radius": 3.0, "revolutions": 2.0,
            "phase_degrees": round(phase, 4), "height_offset": 0.0, "axis": "z",
        })
    sub_drone_object_ids = sorted(o["object_id"] for o in objects if o["object_id"].startswith("submersible_drone_"))
    for i, did in enumerate(sub_drone_object_ids):
        phase = (i / max(1, len(sub_drone_object_ids))) * 360.0
        main_actions.append({
            "type": "object.orbit", "object_id": did,
            "center": [0, 0, 1.6], "radius": 3.5, "revolutions": 1.5,
            "phase_degrees": round(phase, 4), "height_offset": 0.0, "axis": "z",
        })
    beats.append({"beat_id": "beat_main_orbit_dolly", "start": 0.0, "end": duration, "actions": main_actions})

    grow_motion = next((m for m in brief.get("motion", []) if m["action"] == "grow"), None)
    if grow_motion and "greenhouse_001" in object_ids:
        beats.append({
            "beat_id": "beat_greenhouse_growth",
            "start": float(grow_motion["start"]),
            "end":   float(grow_motion["end"]),
            "actions": [{
                "type": "object.scale_animate", "object_id": "greenhouse_001",
                "from": [0.05, 0.05, 0.05], "to": [1.0, 1.0, 1.0],
            }],
        })

    translate_motion = next((m for m in brief.get("motion", []) if m["action"] == "translate" and m["subject"] == "rover_001"), None)
    if translate_motion and "rover_001" in object_ids:
        beats.append({
            "beat_id": "beat_rover_drive",
            "start": float(translate_motion["start"]),
            "end":   float(translate_motion["end"]),
            "actions": [{
                "type": "object.follow_path", "object_id": "rover_001",
                "from": [-4, 0, 0], "to": [4.0, 0, 0],
            }],
        })

    forest_grow = next((m for m in brief.get("motion", []) if m["action"] == "grow" and m["subject"] == "crystal_forest_001"), None)
    if forest_grow and "crystal_forest_001" in object_ids:
        beats.append({
            "beat_id": "beat_forest_growth",
            "start": float(forest_grow["start"]),
            "end":   float(forest_grow["end"]),
            "actions": [{
                "type": "object.scale_animate", "object_id": "crystal_forest_001",
                "from": [0.1, 0.1, 0.1], "to": [1.0, 1.0, 1.0],
            }],
        })

    rl_motion = next((m for m in brief.get("motion", []) if m["action"] == "rotate_loop"), None)
    if rl_motion and rl_motion["subject"] in object_ids:
        beats.append({
            "beat_id": f"beat_{rl_motion['subject']}_rotate_loop",
            "start": float(rl_motion["start"]), "end": float(rl_motion["end"]),
            "actions": [{
                "type": "object.rotate_loop", "object_id": rl_motion["subject"],
                "axis": "z", "revolutions": 1.0, "phase_degrees": 0.0,
            }],
        })

    unfold_motion = next((m for m in brief.get("motion", []) if m["action"] == "unfold"), None)
    if unfold_motion and unfold_motion["subject"] in object_ids:
        beats.append({
            "beat_id": f"beat_{unfold_motion['subject']}_unfold",
            "start": float(unfold_motion["start"]), "end": float(unfold_motion["end"]),
            "actions": [{
                "type": "object.rotate", "object_id": unfold_motion["subject"],
                "from": [0, -1.5, 0], "to": [0, 0, 0],
            }],
        })

    float_motion = next((m for m in brief.get("motion", []) if m["action"] == "float"), None)
    if float_motion and float_motion["subject"] in object_ids:
        beats.append({
            "beat_id": f"beat_{float_motion['subject']}_float",
            "start": float(float_motion["start"]), "end": float(float_motion["end"]),
            "actions": [{
                "type": "object.float", "object_id": float_motion["subject"],
                "amplitude": 0.4, "frequency_hz": 0.25, "axis": "z",
            }],
        })

    pulse_motion = next((m for m in brief.get("motion", []) if m["action"] == "pulse"), None)
    if pulse_motion:
        beats.append({
            "beat_id": "beat_pulse_light",
            "start": float(pulse_motion["start"]), "end": float(pulse_motion["end"]),
            "actions": [{
                "type": "light.pulse", "light_id": "pulse_light",
                "base_energy": 80, "peak_energy": 500, "frequency_hz": 0.8,
            }],
        })

    flash_motion = next((m for m in brief.get("motion", []) if m["action"] == "flash"), None)
    if flash_motion:
        beats.append({
            "beat_id": "beat_flash_light",
            "start": float(flash_motion["start"]), "end": float(flash_motion["end"]),
            "actions": [{
                "type": "light.pulse", "light_id": "flash_light",
                "base_energy": 0, "peak_energy": 2500, "frequency_hz": 0.6,
            }],
        })

    timeline = {"timeline_id": timeline_id, "duration_seconds": duration,
                "fps": int(brief["render"]["fps"]), "beats": beats}

    render_plan = {
        "render_id": state_pack_id,
        "engine": "BLENDER_EEVEE_NEXT",
        "resolution": {"x": int(brief["render"]["resolution"][0]),
                       "y": int(brief["render"]["resolution"][1]),
                       "percentage": 100},
        "fps": int(brief["render"]["fps"]),
        "samples": 32,
        "output": {"path": f"outputs/videos/{state_pack_id}.mp4", "format": "FFMPEG_MP4", "codec": "H264"},
    }

    example_dir.mkdir(parents=True, exist_ok=True)
    (example_dir / "scene_graph.json").write_text(json.dumps(scene_graph, indent=2) + "\n", encoding="utf-8")
    (example_dir / "asset_manifest.json").write_text(json.dumps(asset_manifest, indent=2) + "\n", encoding="utf-8")
    (example_dir / "timeline.json").write_text(json.dumps(timeline, indent=2) + "\n", encoding="utf-8")
    (example_dir / "render_plan.json").write_text(json.dumps(render_plan, indent=2) + "\n", encoding="utf-8")

    state_pack = {
        "state_pack_id": state_pack_id,
        "source_brief_id": brief["brief_id"],
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files": {
            "scene_graph":    str((example_dir / "scene_graph.json").relative_to(REPO_ROOT)).replace("\\", "/"),
            "asset_manifest": str((example_dir / "asset_manifest.json").relative_to(REPO_ROOT)).replace("\\", "/"),
            "timeline":       str((example_dir / "timeline.json").relative_to(REPO_ROOT)).replace("\\", "/"),
            "render_plan":    str((example_dir / "render_plan.json").relative_to(REPO_ROOT)).replace("\\", "/"),
        },
        "created_planes": ["scene_graph", "asset_manifest", "timeline", "render_plan"],
        "resolved_assets": [{"entity_id": eid, "asset_id": rec["asset_id"], "status": rec["status"]}
                            for eid, rec in resolved.items()],
    }
    return state_pack


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", required=True)
    ap.add_argument("--example-dir", required=True)
    ap.add_argument("--state-pack-id", required=True)
    ap.add_argument("--state-pack-out", required=True)
    args = ap.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
    example_dir = Path(args.example_dir).resolve()
    state_pack = compile_state_pack(brief, example_dir, args.state_pack_id)

    out = Path(args.state_pack_out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(state_pack, indent=2) + "\n", encoding="utf-8")

    print(f"[state-pack] {state_pack['state_pack_id']} -> {out.relative_to(REPO_ROOT)}")
    for plane, path in state_pack["files"].items():
        print(f"  {plane:>14}  {path}")
    print(f"  resolved_assets:")
    for ra in state_pack["resolved_assets"]:
        print(f"    {ra['entity_id']:<24} -> {ra['asset_id']} ({ra['status']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
