"""
Apply (lower) a MotionPlan into a fresh timeline.json.

Reads:
  - motion_plan.json (semantic layer)
  - scene_graph.json (for target validation + initial states)
  - existing timeline.json (camera beats are preserved)

For each motion entry, dispatches to actions/<primitive>.py:lower() and
appends the returned beats. Camera-related beats from the existing timeline
are kept verbatim (camera dolly + look_at). Other beats are discarded — the
motion plan is the authoritative motion source.

Writes a new timeline.json in the example directory and prints a summary of
which low-level actions were emitted. Logs `motion_plan_applied` to
mcp_events.jsonl.

Negative-class validation (each surfaces a non-zero exit):
  - unknown_motion_primitive  : type not in REGISTRY
  - motion_missing_target     : target_object_id not in scene_graph
  - motion_out_of_bounds      : start > duration or end > duration
  - motion_zero_duration      : end <= start
  - effect_bad_params         : e.g. amplitude/freq negative

Usage:
    python tools/apply_motion_plan.py <motion_plan.json> <example_dir> [--out <timeline.json>]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from mcp_event_log import log_event  # noqa: E402

SCHEMA_PATH = REPO_ROOT / "schemas" / "motion_plan.schema.json"
ACTIONS_DIR = REPO_ROOT / "actions"

REGISTRY = {
    "motion.orbit_showcase":   "motion_orbit_showcase",
    "motion.growth_reveal":    "motion_growth_reveal",
    "motion.rotate_display":   "motion_rotate_display",
    "motion.unfold_reveal":    "motion_unfold_reveal",
    "motion.float_drift":      "motion_float_drift",
    "effect.lightning_flash":  "effect_lightning_flash",
    "effect.light_pulse":      "effect_light_pulse",
    "effect.cloud_drift":      "effect_cloud_drift",
    "effect.dust_trail":       "effect_dust_trail",
    "effect.energy_glow":      "effect_energy_glow",
}

CAMERA_ACTION_TYPES = {"camera.look_at", "camera.dolly", "camera.move_to"}


def _load_action_module(name: str):
    p = ACTIONS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _validate(plan: dict, scene_graph: dict) -> list[str]:
    errors: list[str] = []
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(plan, schema)
    except jsonschema.ValidationError as e:
        loc = "/".join(str(p) for p in e.absolute_path)
        errors.append(f"schema_violation at /{loc}: {e.message}")
        return errors

    duration = float(scene_graph["duration_seconds"])
    object_ids = {o["object_id"] for o in scene_graph["objects"]}
    light_ids  = {l["light_id"]  for l in scene_graph.get("lights",  [])}
    valid_targets = object_ids | light_ids

    for m in plan["motions"]:
        if m["type"] not in REGISTRY:
            errors.append(f"unknown_motion_primitive {m['motion_id']}: {m['type']}")
            continue
        if m["target_object_id"] not in valid_targets:
            errors.append(f"motion_missing_target {m['motion_id']}: {m['target_object_id']}")
        if m["start"] > duration + 1e-6 or m["end"] > duration + 1e-6:
            errors.append(f"motion_out_of_bounds {m['motion_id']}: t=[{m['start']},{m['end']}] vs duration={duration}")
        if m["end"] <= m["start"]:
            errors.append(f"motion_zero_duration {m['motion_id']}: start={m['start']} end={m['end']}")
        params = m.get("params") or {}
        if "amplitude" in params and float(params["amplitude"]) <= 0:
            errors.append(f"effect_bad_params {m['motion_id']}: amplitude must be > 0")
        if "frequency_hz" in params and float(params["frequency_hz"]) <= 0:
            errors.append(f"effect_bad_params {m['motion_id']}: frequency_hz must be > 0")
        if "peak_energy" in params and float(params["peak_energy"]) < 0:
            errors.append(f"effect_bad_params {m['motion_id']}: peak_energy must be >= 0")

    return errors


def apply_motion_plan(plan: dict, scene_graph: dict, existing_timeline: dict) -> dict:
    fps = int(existing_timeline.get("fps", 24))
    duration = float(scene_graph["duration_seconds"])
    timeline_id = existing_timeline.get("timeline_id", f"timeline_{plan['scene_id']}")

    new_beats: list[dict] = []

    camera_actions = []
    for b in existing_timeline.get("beats", []):
        for a in b.get("actions", []):
            if a.get("type") in CAMERA_ACTION_TYPES:
                camera_actions.append(a)
    if camera_actions:
        new_beats.append({
            "beat_id": "beat_camera_keep",
            "start": 0.0, "end": duration,
            "actions": camera_actions,
        })

    for m in plan["motions"]:
        mod_name = REGISTRY[m["type"]]
        module = _load_action_module(mod_name)
        beats = module.lower(m, scene_graph)
        new_beats.extend(beats)

    new_beats.sort(key=lambda b: b["start"])
    return {
        "timeline_id": timeline_id,
        "duration_seconds": duration,
        "fps": fps,
        "beats": new_beats,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("motion_plan_json")
    ap.add_argument("example_dir")
    ap.add_argument("--out", help="Where to write the new timeline.json (default: <example_dir>/timeline.json)")
    args = ap.parse_args()

    plan = json.loads(Path(args.motion_plan_json).read_text(encoding="utf-8"))
    example_dir = Path(args.example_dir).resolve()
    scene_graph = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    existing_timeline = json.loads((example_dir / "timeline.json").read_text(encoding="utf-8"))

    errors = _validate(plan, scene_graph)
    if errors:
        print(f"[motion-apply] FAIL — {len(errors)} error(s):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        log_event("motion_plan_applied", motion_plan_id=plan["motion_plan_id"],
                  result="fail", errors=errors[:5])
        return 1

    new_timeline = apply_motion_plan(plan, scene_graph, existing_timeline)
    out = Path(args.out).resolve() if args.out else (example_dir / "timeline.json")
    out.write_text(json.dumps(new_timeline, indent=2) + "\n", encoding="utf-8")

    n_actions = sum(len(b["actions"]) for b in new_timeline["beats"])
    print(f"[motion-apply] OK — {len(plan['motions'])} motion(s) lowered into {len(new_timeline['beats'])} beat(s) / {n_actions} action(s) -> {out.relative_to(REPO_ROOT)}")
    log_event("motion_plan_applied", motion_plan_id=plan["motion_plan_id"],
              scene_id=plan["scene_id"], motions=len(plan["motions"]),
              beats_emitted=len(new_timeline["beats"]), result="success")
    return 0


if __name__ == "__main__":
    sys.exit(main())
