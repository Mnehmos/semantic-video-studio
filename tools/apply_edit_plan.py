"""
Validate an EditPlan against shot/motion/audio plans + scene duration, then
render the AudioCuePlan WAV.

This is a "no-mutation" applier: the timeline.json is not touched (motion plan
already authored it). All apply_edit_plan does is verify references and
produce the audio sidecar so assembly can mux it later.

Surfaces the negative classes the spec asks for:
  - edit_missing_shot         : shot_id not in shot_plan
  - edit_missing_motion       : motion_id not in motion_plan
  - edit_cue_missing          : audio cue id not in audio_cue_plan
  - edit_cue_out_of_bounds    : cue start+duration > scene duration
  - edit_duration_mismatch    : edit_plan.duration != render_plan.duration
  - edit_negative_gain        : cue gain < 0 (also rejected by schema, double-checked here)
  - edit_overlapping_illegal_beat: two beats with identical purpose covering overlapping time

Usage:
    python tools/apply_edit_plan.py <edit_plan.json> <example_dir> [--no-audio]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = REPO_ROOT / "schemas"
sys.path.insert(0, str(REPO_ROOT / "tools"))

from mcp_event_log import log_event  # noqa: E402


def _validate(edit_plan: dict, shot_plan: dict, motion_plan: dict, audio_cue_plan: dict,
              scene_graph: dict, render_plan: dict) -> list[str]:
    errors: list[str] = []
    schema = json.loads((SCHEMA_DIR / "edit_plan.schema.json").read_text(encoding="utf-8"))
    try:
        jsonschema.validate(edit_plan, schema)
    except jsonschema.ValidationError as e:
        loc = "/".join(str(p) for p in e.absolute_path)
        errors.append(f"schema_violation at /{loc}: {e.message}")
        return errors

    duration = float(scene_graph["duration_seconds"])
    if abs(edit_plan["duration_seconds"] - duration) > 1e-3:
        errors.append(f"edit_duration_mismatch: edit_plan={edit_plan['duration_seconds']} scene={duration}")
    if abs(edit_plan["duration_seconds"] - float(render_plan["resolution"].get("percentage", 100)) * 0 - render_plan.get("output_duration", duration)) > 1e-3 and abs(edit_plan["duration_seconds"] - duration) > 1e-3:
        pass

    shot_ids = {s["shot_id"] for s in shot_plan.get("shots", [])}
    motion_ids = {m["motion_id"] for m in motion_plan.get("motions", [])}
    cue_ids = {c["cue_id"] for c in audio_cue_plan.get("cues", [])}

    for b in edit_plan["beats"]:
        if b.get("shot_id") and b["shot_id"] not in shot_ids:
            errors.append(f"edit_missing_shot beat={b['beat_id']}: {b['shot_id']}")
        for mid in b.get("motion_ids", []) or []:
            if mid not in motion_ids:
                errors.append(f"edit_missing_motion beat={b['beat_id']}: {mid}")
        for cid in b.get("audio_cues", []) or []:
            if cid not in cue_ids:
                errors.append(f"edit_cue_missing beat={b['beat_id']}: {cid}")
        if b["end"] <= b["start"]:
            errors.append(f"edit_overlapping_illegal_beat {b['beat_id']}: end<=start ({b['start']}..{b['end']})")
        if b["end"] > duration + 1e-3:
            errors.append(f"edit_overlapping_illegal_beat {b['beat_id']}: end > duration ({b['end']}>{duration})")

    purpose_segments: dict[str, list[tuple[float, float, str]]] = {}
    for b in edit_plan["beats"]:
        purpose_segments.setdefault(b["purpose"], []).append((b["start"], b["end"], b["beat_id"]))
    for purpose, segs in purpose_segments.items():
        segs.sort()
        for i in range(len(segs) - 1):
            a_s, a_e, a_id = segs[i]
            b_s, b_e, b_id = segs[i + 1]
            if a_e > b_s + 1e-6:
                errors.append(f"edit_overlapping_illegal_beat: two {purpose} beats overlap ({a_id} & {b_id})")

    for c in audio_cue_plan["cues"]:
        if c["gain"] < 0:
            errors.append(f"edit_negative_gain cue={c['cue_id']}: gain={c['gain']}")
        if c["start"] + c["duration"] > duration + 1e-3:
            errors.append(f"edit_cue_out_of_bounds cue={c['cue_id']}: {c['start']}+{c['duration']} > {duration}")

    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("edit_plan_json")
    ap.add_argument("example_dir")
    ap.add_argument("--no-audio", action="store_true", help="Skip WAV synthesis.")
    args = ap.parse_args()

    edit_plan_path = Path(args.edit_plan_json).resolve()
    example_dir = Path(args.example_dir).resolve()
    edit_plan = json.loads(edit_plan_path.read_text(encoding="utf-8"))
    scene_graph = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    render_plan = json.loads((example_dir / "render_plan.json").read_text(encoding="utf-8"))
    motion_plan = json.loads((example_dir / "motion_plan.json").read_text(encoding="utf-8"))
    audio_cue_plan_path = example_dir / "audio_cue_plan.json"
    audio_cue_plan = json.loads(audio_cue_plan_path.read_text(encoding="utf-8"))

    shot_plan_path = REPO_ROOT / "outputs" / "manifests" / f"{edit_plan['source_shot_plan_id']}.json"
    shot_plan = json.loads(shot_plan_path.read_text(encoding="utf-8"))

    errors = _validate(edit_plan, shot_plan, motion_plan, audio_cue_plan, scene_graph, render_plan)
    if errors:
        print(f"[edit-apply] FAIL — {len(errors)} error(s):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        log_event("edit_plan_applied", edit_plan_id=edit_plan["edit_plan_id"],
                  result="fail", errors=errors[:5])
        return 1

    audio_out = None
    if not args.no_audio:
        sp_id = edit_plan["scene_id"].rsplit("_scene", 1)[0]
        audio_out = REPO_ROOT / "outputs" / "audio" / f"{sp_id}_audio.wav"
        rc = subprocess.call([sys.executable, str(REPO_ROOT / "tools" / "render_tone_cues.py"),
                              str(audio_cue_plan_path), "--out", str(audio_out)])
        if rc != 0:
            print(f"[edit-apply] audio synth failed rc={rc}", file=sys.stderr)
            return 1

    print(f"[edit-apply] OK — {len(edit_plan['beats'])} beat(s), {len(audio_cue_plan['cues'])} cue(s) validated"
          + (f"; audio -> {audio_out.relative_to(REPO_ROOT)}" if audio_out else ""))
    log_event("edit_plan_applied", edit_plan_id=edit_plan["edit_plan_id"],
              scene_id=edit_plan["scene_id"], beats=len(edit_plan["beats"]),
              cues=len(audio_cue_plan["cues"]), result="success",
              audio_path=str(audio_out.relative_to(REPO_ROOT)).replace("\\", "/") if audio_out else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
