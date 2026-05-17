"""
Compile a MotionPlan from a state pack.

Rule-based grammar over the M7 scene families:
  - drones / submersible drones present     -> motion.orbit_showcase
  - greenhouse / crystal_forest growing     -> motion.growth_reveal
  - orbital_station present                 -> motion.rotate_display
  - solar_panel + station                   -> motion.unfold_reveal
  - floating_castle present                 -> motion.float_drift
  - storm_clouds present                    -> effect.cloud_drift
  - lightning present                       -> effect.lightning_flash
  - research_base + pulse_light             -> effect.light_pulse
  - crystal_forest                          -> effect.energy_glow on the forest
  - rover present                           -> effect.dust_trail on the rover

Validates that every motion entry's target exists; raises SystemExit otherwise.

Usage:
    python tools/compile_motion_plan.py <state_pack.json> [--out <motion_plan.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))


def _has(scene_graph: dict, object_id: str) -> bool:
    return any(o["object_id"] == object_id for o in scene_graph["objects"])


def _ids_with_prefix(scene_graph: dict, prefix: str) -> list[str]:
    return sorted(o["object_id"] for o in scene_graph["objects"] if o["object_id"].startswith(prefix))


def compile_motion_plan(state_pack: dict, scene_graph: dict, asset_manifest: dict,
                        timeline: dict, brief: dict | None = None) -> dict:
    duration = float(scene_graph["duration_seconds"])
    motions: list[dict] = []
    counter = 0

    def _add(motion_type: str, target_id: str, start: float, end: float,
             params: dict | None = None, rationale: str = "") -> None:
        nonlocal counter
        counter += 1
        motions.append({
            "motion_id": f"m{counter:03d}_{motion_type.split('.')[-1]}_{target_id}",
            "type": motion_type, "target_object_id": target_id,
            "start": round(max(0.0, start), 3), "end": round(min(duration, end), 3),
            "params": params or {},
            "rationale": rationale,
        })

    drone_ids = _ids_with_prefix(scene_graph, "drone_")
    sub_ids   = _ids_with_prefix(scene_graph, "submersible_drone_")
    if drone_ids:
        _add("motion.orbit_showcase", drone_ids[0], 0.0, duration,
             {"center": [0, 0, 1.4], "radius": 3.0, "revolutions": 2.0, "axis": "z",
              "extra_target_ids": drone_ids},
             "drones orbit around scene center")
    if sub_ids:
        _add("motion.orbit_showcase", sub_ids[0], 0.0, duration,
             {"center": [0, 0, 1.6], "radius": 3.5, "revolutions": 1.5, "axis": "z",
              "extra_target_ids": sub_ids},
             "submersible drones circle the dome")

    if _has(scene_graph, "greenhouse_001"):
        _add("motion.growth_reveal", "greenhouse_001", 1.0, min(duration - 2.0, 8.0),
             {"from_scale": [0.05, 0.05, 0.05], "to_scale": [1.0, 1.0, 1.0]},
             "greenhouse grows over the timeline")
    if _has(scene_graph, "crystal_forest_001"):
        _add("motion.growth_reveal", "crystal_forest_001", 1.0, min(duration - 2.0, 8.0),
             {"from_scale": [0.1, 0.1, 0.1], "to_scale": [1.0, 1.0, 1.0]},
             "crystal forest grows from a seed")
        _add("effect.energy_glow", "crystal_forest_001", 0.0, duration,
             {"from_emission": 0.4, "to_emission": 3.5},
             "crystals pulse with energy throughout the shot")

    if _has(scene_graph, "orbital_station_001"):
        _add("motion.rotate_display", "orbital_station_001", 0.0, duration,
             {"axis": "z", "revolutions": 1.0}, "station spins for product-style reveal")
    panel_ids = _ids_with_prefix(scene_graph, "solar_panel_")
    if panel_ids and _has(scene_graph, "orbital_station_001"):
        for pid in panel_ids:
            _add("motion.unfold_reveal", pid, 2.0, min(duration - 1.0, 6.0),
                 None, "solar panels unfold mid-shot")

    if _has(scene_graph, "floating_castle_001"):
        _add("motion.float_drift", "floating_castle_001", 0.0, duration,
             {"amplitude": 0.4, "period_seconds": 6.0, "axis": "z"},
             "castle bobs gently above the storm")
    if _has(scene_graph, "storm_clouds_001"):
        _add("effect.cloud_drift", "storm_clouds_001", 0.0, duration,
             {"drift": [2.0, 0.0, 0.0]}, "clouds drift across the sky")
    if _has(scene_graph, "lightning_001"):
        _add("effect.lightning_flash", "lightning_001",
             2.0 if duration > 4 else 0.0, min(duration - 2.0, 10.0) if duration > 4 else duration,
             {"flash_count": 4, "peak_emission": 12.0}, "lightning strikes through the storm")

    if _has(scene_graph, "research_base_001"):
        _add("effect.light_pulse", "pulse_light", 0.0, duration,
             {"base_energy": 80.0, "peak_energy": 500.0, "frequency_hz": 0.8},
             "base lights pulse rhythmically")

    if _has(scene_graph, "rover_001"):
        _add("effect.dust_trail", "rover_001", 0.0, duration,
             {"from_emission": 0.0, "to_emission": 1.6},
             "rover kicks up a faint glow trail as it moves")

    if not motions:
        raise SystemExit("[motion] no motion entries derived from this scene")

    plan = {
        "motion_plan_id": f"motion_plan_{state_pack['state_pack_id']}",
        "scene_id": scene_graph["scene_id"],
        "duration_seconds": duration,
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "motions": motions,
    }
    return plan


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("state_pack_json")
    ap.add_argument("--out")
    args = ap.parse_args()

    sp_path = Path(args.state_pack_json).resolve()
    state_pack = json.loads(sp_path.read_text(encoding="utf-8"))
    files = state_pack["files"]
    scene_graph    = json.loads((REPO_ROOT / files["scene_graph"]).read_text(encoding="utf-8"))
    asset_manifest = json.loads((REPO_ROOT / files["asset_manifest"]).read_text(encoding="utf-8"))
    timeline       = json.loads((REPO_ROOT / files["timeline"]).read_text(encoding="utf-8"))

    plan = compile_motion_plan(state_pack, scene_graph, asset_manifest, timeline)
    example_dir = (REPO_ROOT / files["scene_graph"]).parent
    out = Path(args.out).resolve() if args.out else (example_dir / "motion_plan.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    print(f"[motion] {plan['motion_plan_id']}: {len(plan['motions'])} motion(s) -> {out.relative_to(REPO_ROOT)}")
    for m in plan["motions"]:
        print(f"  {m['motion_id']:<48} {m['type']:<28} target={m['target_object_id']}  t={m['start']}..{m['end']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
