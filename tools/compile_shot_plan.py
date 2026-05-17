"""
Compile a ShotPlan from a state pack.

Rule-based grammar:
  - growing object               -> growth_reveal
  - hero solo (no relationship)  -> hero_reveal
  - hero + supporting/object     -> relationship_reveal
  - strong environment objects   -> environment_reveal (added as extra shot)

The result references real scene_graph object_ids. Targets are validated
against the scene before writing.

Usage:
    python tools/compile_shot_plan.py <state_pack.json> [--out <shot_plan.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))


HERO_TYPES_PRIORITY = [
    "structure.greenhouse", "structure.research_base", "structure.floating_castle",
    "structure.orbital_station", "environment.crystal_forest",
    "vehicle.rover", "structure.monolith",
]
ENVIRONMENT_TYPES = {
    "environment.terrain", "environment.storm_clouds", "celestial.planet",
    "effect.lightning", "celestial.moon",
}


def _load_assets(scene_graph: dict, asset_manifest: dict) -> dict[str, dict]:
    am_by_id = {a["asset_id"]: a for a in asset_manifest["assets"]}
    return {o["object_id"]: am_by_id.get(o["asset_id"], {}) for o in scene_graph["objects"]}


def _object_type(scene_obj: dict, asset_by_object_id: dict[str, dict]) -> str:
    return asset_by_object_id.get(scene_obj["object_id"], {}).get("type", "unknown")


def compile_shot_plan(state_pack: dict, scene_graph: dict, asset_manifest: dict,
                      timeline: dict, brief: dict | None = None) -> dict:
    duration = float(scene_graph["duration_seconds"])
    asset_by_object_id = _load_assets(scene_graph, asset_manifest)
    objects = scene_graph["objects"]
    object_ids = {o["object_id"] for o in objects}

    objs_by_type: dict[str, list[dict]] = {}
    for o in objects:
        t = _object_type(o, asset_by_object_id)
        objs_by_type.setdefault(t, []).append(o)

    hero_object = None
    for ht in HERO_TYPES_PRIORITY:
        if ht in objs_by_type and objs_by_type[ht]:
            hero_object = objs_by_type[ht][0]
            break
    if hero_object is None and objects:
        hero_object = objects[0]
    if hero_object is None:
        raise SystemExit("[shot] scene has no objects to frame.")

    growing_objects = []
    for beat in timeline.get("beats", []):
        for a in beat.get("actions", []):
            if a.get("type") == "object.scale_animate":
                from_scale = a.get("from", [1, 1, 1])
                to_scale = a.get("to", [1, 1, 1])
                if to_scale[0] > from_scale[0] * 1.05:
                    growing_objects.append(a["object_id"])

    relationship_partner = None
    for o in objects:
        if o["object_id"] == hero_object["object_id"]:
            continue
        ot = _object_type(o, asset_by_object_id)
        if ot in ENVIRONMENT_TYPES:
            continue
        if ot in ("vehicle.drone", "vehicle.submersible_drone"):
            continue  # drones are circling, handled differently
        if ot in HERO_TYPES_PRIORITY or ot in ("celestial.planet",):
            relationship_partner = o
            break

    env_objects = [o for o in objects if _object_type(o, asset_by_object_id) in ENVIRONMENT_TYPES]

    shots: list[dict] = []
    shot_index = 0

    def _next_id() -> str:
        nonlocal shot_index
        shot_index += 1
        return f"shot_{shot_index:03d}"

    if hero_object["object_id"] in growing_objects:
        shots.append({
            "shot_id": _next_id(), "type": "growth_reveal",
            "target_object_id": hero_object["object_id"],
            "start": 0.0, "end": duration,
            "framing": {
                "mode": "fit_target", "screen_coverage": 0.45,
                "safe_margin_percent": 15, "azimuth_degrees": -55.0, "elevation_degrees": 22.0,
            },
            "rationale": f"{hero_object['object_id']} scales up over the timeline",
        })
    elif relationship_partner is not None:
        shots.append({
            "shot_id": _next_id(), "type": "relationship_reveal",
            "target_object_ids": [hero_object["object_id"], relationship_partner["object_id"]],
            "start": 0.0, "end": duration,
            "framing": {
                "mode": "fit_group", "screen_coverage": 0.55,
                "safe_margin_percent": 12, "azimuth_degrees": -55.0, "elevation_degrees": 18.0,
            },
            "rationale": f"{hero_object['object_id']} and {relationship_partner['object_id']} share the frame",
        })
    else:
        shots.append({
            "shot_id": _next_id(), "type": "hero_reveal",
            "target_object_id": hero_object["object_id"],
            "start": 0.0, "end": duration,
            "framing": {
                "mode": "fit_target", "screen_coverage": 0.40,
                "safe_margin_percent": 12, "azimuth_degrees": -45.0, "elevation_degrees": 20.0,
            },
            "rationale": f"single hero {hero_object['object_id']}",
        })

    has_storm_or_lightning = any(_object_type(o, asset_by_object_id) in {"environment.storm_clouds", "effect.lightning"} for o in objects)
    has_terrain = any(_object_type(o, asset_by_object_id) == "environment.terrain" for o in objects)
    if (has_storm_or_lightning or has_terrain) and env_objects and shots[0]["type"] != "environment_reveal":
        env_targets = sorted({hero_object["object_id"]} | {o["object_id"] for o in env_objects})
        shots.append({
            "shot_id": _next_id(), "type": "environment_reveal",
            "target_object_ids": env_targets,
            "start": 0.0, "end": duration,
            "framing": {
                "mode": "fit_with_environment", "screen_coverage": 0.65,
                "safe_margin_percent": 10, "azimuth_degrees": -30.0, "elevation_degrees": 10.0,
            },
            "rationale": "scene includes environment objects (terrain/storm/planet/etc.)",
        })

    for s in shots:
        if "target_object_id" in s and s["target_object_id"] not in object_ids:
            raise SystemExit(f"[shot] target_object_id {s['target_object_id']} not in scene_graph")
        for tid in s.get("target_object_ids", []):
            if tid not in object_ids:
                raise SystemExit(f"[shot] target_object_ids has unknown id: {tid}")

    plan = {
        "shot_plan_id": f"shot_plan_{state_pack['state_pack_id']}",
        "scene_id": scene_graph["scene_id"],
        "source_brief_id": (brief or {}).get("brief_id") or state_pack.get("source_brief_id", ""),
        "duration_seconds": duration,
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "shots": shots,
    }
    return plan


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("state_pack_json")
    ap.add_argument("--out", help="Where to write the shot_plan JSON (default: alongside the state pack).")
    args = ap.parse_args()

    sp_path = Path(args.state_pack_json).resolve()
    state_pack = json.loads(sp_path.read_text(encoding="utf-8"))
    files = state_pack["files"]
    scene_graph    = json.loads((REPO_ROOT / files["scene_graph"]).read_text(encoding="utf-8"))
    asset_manifest = json.loads((REPO_ROOT / files["asset_manifest"]).read_text(encoding="utf-8"))
    timeline       = json.loads((REPO_ROOT / files["timeline"]).read_text(encoding="utf-8"))
    brief_path = REPO_ROOT / files["scene_graph"].rsplit("/", 1)[0] / "production_brief.json"
    brief = json.loads(brief_path.read_text(encoding="utf-8")) if brief_path.exists() else None

    plan = compile_shot_plan(state_pack, scene_graph, asset_manifest, timeline, brief)
    out = Path(args.out).resolve() if args.out else (REPO_ROOT / "outputs" / "manifests" / f"{plan['shot_plan_id']}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    print(f"[shot] {plan['shot_plan_id']} -> {out.relative_to(REPO_ROOT)}")
    for s in plan["shots"]:
        tgt = s.get("target_object_id") or ",".join(s.get("target_object_ids", []))
        print(f"  {s['shot_id']:<10} {s['type']:<22} targets={tgt}  coverage={s['framing']['screen_coverage']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
