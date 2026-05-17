"""
Asset registry core.

This is the data layer for the backlot. Other tools (query, match, forge,
register, validate) sit on top of this. The registry lives at
assets/registry/asset_registry.json and is the single durable index of
reusable assets in the project.

CLI:
    python tools/asset_registry.py init           # write empty registry if missing
    python tools/asset_registry.py seed           # populate from known existing assets
    python tools/asset_registry.py list           # print one line per asset
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

REGISTRY_PATH = REPO_ROOT / "assets" / "registry" / "asset_registry.json"
SCHEMA_DIR = REPO_ROOT / "schemas"


def _now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load_registry() -> dict:
    if not REGISTRY_PATH.exists():
        return {"registry_version": 1, "updated_at": _now_utc(), "assets": []}
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def save_registry(reg: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    reg["updated_at"] = _now_utc()
    REGISTRY_PATH.write_text(json.dumps(reg, indent=2) + "\n", encoding="utf-8")


def upsert(reg: dict, record: dict) -> bool:
    """Insert or replace by asset_id. Returns True if added new, False if replaced."""
    for i, existing in enumerate(reg["assets"]):
        if existing["asset_id"] == record["asset_id"]:
            reg["assets"][i] = record
            return False
    reg["assets"].append(record)
    return True


def find_by_id(reg: dict, asset_id: str) -> dict | None:
    for a in reg["assets"]:
        if a["asset_id"] == asset_id:
            return a
    return None


# ---------------------------------------------------------------------------
# Seed: build records for the assets that already exist across examples + tools
# ---------------------------------------------------------------------------

SEED_RECORDS: list[dict] = [
    {
        "asset_id": "alien_desert_ground_v001",
        "name": "Alien desert ground plane",
        "type": "environment.ground_plane",
        "version": 1, "status": "approved",
        "source_method": "procedural_blender", "generator": "primitive_ground",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi", "alien"],
        "description": "Wide subdivided ground plane with subtle violet emission.",
        "interfaces": ["environment.ground_plane.v1"],
        "capabilities": ["glow", "environment.ground"],
        "dimensions": {"unit": "meters", "width": 80, "height": 0.05, "depth": 80},
        "anchors": {"origin": [0, 0, 0]},
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "examples/alien_rover/asset_manifest.json", "created_at": _now_utc()},
    },
    {
        "asset_id": "rover_proxy_v001",
        "name": "Low-poly rover proxy (v1, deprecated)",
        "type": "vehicle.rover",
        "version": 1, "status": "deprecated",
        "source_method": "procedural_blender", "generator": "primitive_rover",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi"],
        "description": "Original procedural rover: body + cab + 4 wheels. Superseded by v002 (chassis + cab w/ emissive windows + antenna + headlights).",
        "interfaces": ["vehicle.rover.v1"],
        "capabilities": ["move.forward", "turn", "idle"],
        "dimensions": {"unit": "meters", "width": 1.4, "height": 0.7, "depth": 2.0},
        "anchors": {"camera_focus": [0, 0, 0.6], "front": [0, 1, 0.4], "ground_contact": [0, 0, 0]},
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "examples/alien_rover/asset_manifest.json", "created_at": _now_utc()},
    },
    {
        "asset_id": "rover_proxy_v002",
        "name": "Low-poly rover proxy (v2, approved)",
        "type": "vehicle.rover",
        "version": 2, "status": "approved",
        "source_method": "procedural_blender", "generator": "primitive_rover_v002",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi"],
        "description": "Upgraded procedural rover: chassis + emissive cab windows + hub wheels + antenna mast + headlights.",
        "interfaces": ["vehicle.rover.v1"],
        "capabilities": ["move.forward", "turn", "idle"],
        "dimensions": {"unit": "meters", "width": 1.4, "height": 0.7, "depth": 2.0},
        "anchors": {"camera_focus": [0, 0, 0.6], "front": [0, 1, 0.4], "ground_contact": [0, 0, 0]},
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "blender/render_scene.py", "created_at": _now_utc()},
    },
    {
        "asset_id": "black_monolith_v001",
        "name": "Black emissive monolith",
        "type": "structure.monolith",
        "version": 1, "status": "approved",
        "source_method": "procedural_blender", "generator": "primitive_monolith",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi", "alien"],
        "description": "Tall thin obsidian-style slab with violet emission.",
        "interfaces": ["structure.monolith.v1"],
        "capabilities": ["glow"],
        "dimensions": {"unit": "meters", "width": 1.2, "height": 4.5, "depth": 0.4},
        "anchors": {"camera_focus": [0, 0, 1.5], "base": [0, 0, 0]},
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "examples/alien_rover/asset_manifest.json", "created_at": _now_utc()},
    },
    {
        "asset_id": "moon_proxy_v001",
        "name": "Emissive moon proxy",
        "type": "celestial.moon",
        "version": 1, "status": "approved",
        "source_method": "procedural_blender", "generator": "primitive_sphere",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi"],
        "description": "Smooth-shaded emissive sphere usable as a moon or sun.",
        "interfaces": ["celestial.moon.v1"],
        "capabilities": ["rise", "glow"],
        "dimensions": {"unit": "meters", "width": 1.5, "height": 1.5, "depth": 1.5},
        "anchors": {"camera_focus": [0, 0, 0]},
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "examples/alien_rover/asset_manifest.json", "created_at": _now_utc()},
    },
    {
        "asset_id": "greenhouse_proxy_v001",
        "name": "Glass greenhouse dome (low-poly)",
        "type": "structure.greenhouse",
        "version": 1, "status": "approved",
        "source_method": "procedural_blender", "generator": "primitive_greenhouse",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi", "mars"],
        "description": "Foundation ring + glass dome + radial frame ribs + beacon. Built to scale-grow from a seed scale to full size.",
        "interfaces": ["structure.greenhouse.v1"],
        "capabilities": ["scale.grow", "glow"],
        "dimensions": {"unit": "meters", "width": 2.8, "height": 2.2, "depth": 2.8},
        "anchors": {"camera_focus": [0, 0, 1.2], "ground_contact": [0, 0, 0], "beacon": [0, 0, 1.45]},
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "examples/mars_greenhouse/asset_manifest.json", "created_at": _now_utc()},
    },
    {
        "asset_id": "drone_proxy_v001",
        "name": "Low-poly maintenance drone",
        "type": "vehicle.drone",
        "version": 1, "status": "approved",
        "source_method": "procedural_blender", "generator": "primitive_drone",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi"],
        "description": "Hex body + 4 rotor arms + underbelly nav light. Built for orbit and hover capabilities.",
        "interfaces": ["vehicle.drone.v1"],
        "capabilities": ["orbit", "hover"],
        "dimensions": {"unit": "meters", "width": 0.6, "height": 0.25, "depth": 0.6},
        "anchors": {"camera_focus": [0, 0, 0], "orbit_origin": [0, 0, 0]},
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "examples/mars_greenhouse/asset_manifest.json", "created_at": _now_utc()},
    },
    {
        "asset_id": "mars_terrain_proxy_v001",
        "name": "Rust-colored Martian terrain",
        "type": "environment.terrain",
        "version": 1, "status": "approved",
        "source_method": "procedural_blender", "generator": "primitive_mars_terrain",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi", "mars"],
        "description": "Wide flat ground plane in rust red with warm rim emission.",
        "interfaces": ["environment.terrain.v1"],
        "capabilities": ["environment.ground"],
        "dimensions": {"unit": "meters", "width": 80, "height": 0.05, "depth": 80},
        "anchors": {"origin": [0, 0, 0]},
        "orientation": {"forward_axis": "+Y", "up_axis": "+Z"},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "examples/mars_greenhouse/asset_manifest.json", "created_at": _now_utc()},
    },
    {
        "asset_id": "sky_violet_proxy_v001",
        "name": "Violet sky / atmosphere preset",
        "type": "environment.sky",
        "version": 1, "status": "approved",
        "source_method": "procedural_blender", "generator": "sky_environment_apply",
        "style_tags": ["low_poly", "cinematic_proxy", "sci_fi", "violet"],
        "description": "Atmospheric environment preset that sets the world background to violet. No geometry.",
        "interfaces": ["environment.sky.v1"],
        "capabilities": ["environment.sky"],
        "anchors": {"world": [0, 0, 0]},
        "paths": {},
        "provenance": {"created_by": "asset_registry.seed", "created_from": "examples/mars_greenhouse/asset_manifest.json", "created_at": _now_utc()},
    },
]


def seed(reg: dict | None = None) -> dict:
    reg = reg or load_registry()
    for rec in SEED_RECORDS:
        upsert(reg, rec)
    save_registry(reg)
    return reg


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("seed")
    sub.add_parser("list")
    args = ap.parse_args()

    if args.cmd == "init":
        if REGISTRY_PATH.exists():
            print(f"[registry] already exists: {REGISTRY_PATH.relative_to(REPO_ROOT)}")
        else:
            save_registry({"registry_version": 1, "updated_at": _now_utc(), "assets": []})
            print(f"[registry] initialized: {REGISTRY_PATH.relative_to(REPO_ROOT)}")
        return 0

    if args.cmd == "seed":
        before = len(load_registry().get("assets", []))
        reg = seed()
        after = len(reg["assets"])
        print(f"[registry] seeded: assets {before} -> {after} (path: {REGISTRY_PATH.relative_to(REPO_ROOT)})")
        from mcp_event_log import log_event
        log_event("asset_registry_seeded", actor="asset_registry",
                  asset_count=after, registry_path=str(REGISTRY_PATH.relative_to(REPO_ROOT)).replace("\\", "/"))
        return 0

    if args.cmd == "list":
        reg = load_registry()
        for a in reg["assets"]:
            print(f"  {a['asset_id']:<32} {a['type']:<28} v{a['version']:<3} {a['status']:<10} caps={','.join(a['capabilities'])}")
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
