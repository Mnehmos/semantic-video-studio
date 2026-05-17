"""
Forge a procedural proxy asset for a request that no existing asset can serve.

For M6 the forge supports a closed set of procedural families. Each family
maps a request `type` to:
  - a generator name (must exist in blender/render_scene.py and the MCP build runtime)
  - default dimensions, anchors, capabilities, interfaces
The forged AssetRecord is registered, validated, and a provenance event is
written. Forge does not render previews — preview generation is a separate
optional step (and the registry's `paths.preview` may be empty until then).

Usage:
    python tools/asset_forge.py --request <asset_request.json>
    python tools/asset_forge.py --request <asset_request.json> --asset-id-suffix v002
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from asset_registry import load_registry, save_registry, upsert  # noqa: E402
from asset_validate_interface import validate_record  # noqa: E402
from mcp_event_log import log_event  # noqa: E402


def _now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


FORGE_TEMPLATES = {
    "vehicle.rover": {
        "name": "Procedurally-forged rover proxy",
        "generator": "primitive_rover_v002",
        "interfaces": ["vehicle.rover.v1"],
        "capabilities": ["move.forward", "turn", "idle"],
        "dimensions": {"unit": "meters", "width": 1.4, "height": 0.7, "depth": 2.0},
        "anchors": {"camera_focus": [0, 0, 0.6], "front": [0, 1, 0.4], "ground_contact": [0, 0, 0]},
    },
    "vehicle.drone": {
        "name": "Procedurally-forged drone proxy",
        "generator": "primitive_drone",
        "interfaces": ["vehicle.drone.v1"],
        "capabilities": ["orbit", "hover"],
        "dimensions": {"unit": "meters", "width": 0.6, "height": 0.25, "depth": 0.6},
        "anchors": {"camera_focus": [0, 0, 0], "orbit_origin": [0, 0, 0]},
    },
    "structure.greenhouse": {
        "name": "Procedurally-forged greenhouse proxy",
        "generator": "primitive_greenhouse",
        "interfaces": ["structure.greenhouse.v1"],
        "capabilities": ["scale.grow", "glow"],
        "dimensions": {"unit": "meters", "width": 2.8, "height": 2.2, "depth": 2.8},
        "anchors": {"camera_focus": [0, 0, 1.2], "ground_contact": [0, 0, 0], "beacon": [0, 0, 1.45]},
    },
    "structure.monolith": {
        "name": "Procedurally-forged monolith proxy",
        "generator": "primitive_monolith",
        "interfaces": ["structure.monolith.v1"],
        "capabilities": ["glow"],
        "dimensions": {"unit": "meters", "width": 1.2, "height": 4.5, "depth": 0.4},
        "anchors": {"camera_focus": [0, 0, 1.5], "base": [0, 0, 0]},
    },
    "environment.terrain": {
        "name": "Procedurally-forged terrain proxy",
        "generator": "primitive_mars_terrain",
        "interfaces": ["environment.terrain.v1"],
        "capabilities": ["environment.ground"],
        "dimensions": {"unit": "meters", "width": 80, "height": 0.05, "depth": 80},
        "anchors": {"origin": [0, 0, 0]},
    },
    "celestial.moon": {
        "name": "Procedurally-forged moon proxy",
        "generator": "primitive_sphere",
        "interfaces": ["celestial.moon.v1"],
        "capabilities": ["rise", "glow"],
        "dimensions": {"unit": "meters", "width": 1.5, "height": 1.5, "depth": 1.5},
        "anchors": {"camera_focus": [0, 0, 0]},
    },
    "celestial.planet": {
        "name": "Procedurally-forged planet proxy",
        "generator": "primitive_planet",
        "interfaces": ["celestial.planet.v1"],
        "capabilities": ["glow"],
        "dimensions": {"unit": "meters", "width": 5.0, "height": 5.0, "depth": 5.0},
        "anchors": {"camera_focus": [0, 0, 0]},
    },
    "environment.crystal_forest": {
        "name": "Procedurally-forged crystal forest patch",
        "generator": "primitive_crystal_forest",
        "interfaces": ["environment.crystal_forest.v1"],
        "capabilities": ["glow", "environment.ground"],
        "dimensions": {"unit": "meters", "width": 8.0, "height": 2.5, "depth": 8.0},
        "anchors": {"origin": [0, 0, 0], "camera_focus": [0, 0, 1.0]},
    },
    "structure.crystal_tree": {
        "name": "Procedurally-forged crystal tree",
        "generator": "primitive_crystal_tree",
        "interfaces": ["structure.crystal_tree.v1"],
        "capabilities": ["scale.grow", "glow"],
        "dimensions": {"unit": "meters", "width": 0.7, "height": 2.5, "depth": 0.7},
        "anchors": {"camera_focus": [0, 0, 1.2], "ground_contact": [0, 0, 0]},
    },
    "structure.orbital_station": {
        "name": "Procedurally-forged orbital station",
        "generator": "primitive_orbital_station",
        "interfaces": ["structure.orbital_station.v1"],
        "capabilities": ["glow"],
        "dimensions": {"unit": "meters", "width": 3.4, "height": 1.6, "depth": 3.4},
        "anchors": {"camera_focus": [0, 0, 0], "ring": [0, 0, 0]},
    },
    "component.solar_panel": {
        "name": "Procedurally-forged solar panel",
        "generator": "primitive_solar_panel",
        "interfaces": ["component.solar_panel.v1"],
        "capabilities": ["glow"],
        "dimensions": {"unit": "meters", "width": 2.4, "height": 0.1, "depth": 1.2},
        "anchors": {"camera_focus": [0, 0, 0], "hinge": [-1.2, 0, 0]},
    },
    "structure.research_base": {
        "name": "Procedurally-forged research base",
        "generator": "primitive_research_base",
        "interfaces": ["structure.research_base.v1"],
        "capabilities": ["glow"],
        "dimensions": {"unit": "meters", "width": 3.2, "height": 1.8, "depth": 3.2},
        "anchors": {"camera_focus": [0, 0, 0.9], "ground_contact": [0, 0, 0]},
    },
    "vehicle.submersible_drone": {
        "name": "Procedurally-forged submersible drone",
        "generator": "primitive_submersible_drone",
        "interfaces": ["vehicle.submersible_drone.v1"],
        "capabilities": ["orbit", "hover"],
        "dimensions": {"unit": "meters", "width": 1.1, "height": 0.5, "depth": 0.7},
        "anchors": {"camera_focus": [0, 0, 0], "orbit_origin": [0, 0, 0]},
    },
    "structure.floating_castle": {
        "name": "Procedurally-forged floating castle",
        "generator": "primitive_floating_castle",
        "interfaces": ["structure.floating_castle.v1"],
        "capabilities": ["float", "glow"],
        "dimensions": {"unit": "meters", "width": 3.0, "height": 3.0, "depth": 3.0},
        "anchors": {"camera_focus": [0, 0, 1.5], "base": [0, 0, 0]},
    },
    "environment.storm_clouds": {
        "name": "Procedurally-forged storm clouds",
        "generator": "primitive_storm_clouds",
        "interfaces": ["environment.storm_clouds.v1"],
        "capabilities": ["environment.weather"],
        "dimensions": {"unit": "meters", "width": 18.0, "height": 1.5, "depth": 18.0},
        "anchors": {"origin": [0, 0, 0]},
    },
    "effect.lightning": {
        "name": "Procedurally-forged lightning bolt",
        "generator": "primitive_lightning",
        "interfaces": ["effect.lightning.v1"],
        "capabilities": ["flash", "glow"],
        "dimensions": {"unit": "meters", "width": 0.3, "height": 6.0, "depth": 0.3},
        "anchors": {"camera_focus": [0, 0, 0], "base": [0, 0, -3.0]},
    },
}


def _next_version(reg: dict, type_: str) -> int:
    versions = [a["version"] for a in reg["assets"] if a["type"] == type_]
    return max(versions, default=0) + 1


def forge(request: dict) -> dict:
    type_ = request["type"]
    template = FORGE_TEMPLATES.get(type_)
    if template is None:
        raise SystemExit(f"[forge] no procedural family for type {type_!r}. M6 supports: {sorted(FORGE_TEMPLATES)}")

    reg = load_registry()
    version = _next_version(reg, type_)
    family_base = type_.split(".")[-1]
    asset_id = f"{family_base}_proxy_v{version:03d}"
    while any(a["asset_id"] == asset_id for a in reg["assets"]):
        version += 1
        asset_id = f"{family_base}_proxy_v{version:03d}"

    style_tags = list({*request.get("style_tags", []), "low_poly", "cinematic_proxy"})

    record = {
        "asset_id": asset_id,
        "name": template["name"],
        "type": type_,
        "version": version,
        "status": "approved",
        "source_method": "procedural_blender",
        "generator": template["generator"],
        "style_tags": sorted(style_tags),
        "description": request.get("description", template["name"]),
        "interfaces": list(set(template["interfaces"] + list(request.get("required_interfaces", []) or []))),
        "capabilities": list(set(template["capabilities"] + list(request.get("required_capabilities", []) or []))),
        "dimensions": template["dimensions"],
        "anchors": template["anchors"],
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {
            "created_by": "asset_forge",
            "created_from": f"request:{request['request_id']}",
            "created_at": _now_utc(),
        },
    }

    ok, errors = validate_record(record)
    if not ok:
        raise SystemExit(f"[forge] generated record failed validation: {errors}")

    upsert(reg, record)
    save_registry(reg)

    log_event("asset_forged", actor="asset_forge",
              asset_id=asset_id, type=type_, request_id=request["request_id"],
              interfaces=record["interfaces"], capabilities=record["capabilities"])
    log_event("asset_registered", actor="asset_forge",
              asset_id=asset_id, type=type_, source_method="procedural_blender")

    return record


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--request", required=True)
    ap.add_argument("--out", help="Where to write the resulting asset record JSON (optional).")
    args = ap.parse_args()

    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    record = forge(request)
    print(json.dumps(record, indent=2))
    if args.out:
        out = Path(args.out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
