"""
Compile an EditPlan + AudioCuePlan from a scene's existing state pack +
shot plan + motion plan.

Rule-based per scene family:
  - greenhouse/crystal growing  -> 3-beat: reveal/action_peak/hold + rise_tone synced to growth
  - rover + monolith (relationship) -> 3-beat: establish/action_peak/hold + low_tone + pulse_tone
  - orbital station + panels    -> 3-beat: establish/action_peak/hold + pulse_tone during unfold
  - research base + drones      -> ambience low_tone for full duration + pulse_tone for light pulses
  - floating castle + storm     -> establish/action_peak(lightning+thunder noise_burst)/hold

Always emits at least one ambience cue spanning the full duration. All beat
shot/motion references point at the actual compiled shot_plan / motion_plan
for the scene.

Usage:
    python tools/compile_edit_plan.py <state_pack.json> [--out-edit <edit.json>] [--out-audio <audio.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))


def _has(scene_graph: dict, oid: str) -> bool:
    return any(o["object_id"] == oid for o in scene_graph["objects"])


def _ids_with_prefix(scene_graph: dict, prefix: str) -> list[str]:
    return sorted(o["object_id"] for o in scene_graph["objects"] if o["object_id"].startswith(prefix))


def _motion_ids_by_type(motion_plan: dict, *types: str) -> list[str]:
    out = []
    for m in motion_plan.get("motions", []):
        if m["type"] in types:
            out.append(m["motion_id"])
    return out


def _first_shot(shot_plan: dict) -> str | None:
    shots = shot_plan.get("shots", [])
    return shots[0]["shot_id"] if shots else None


def _last_shot(shot_plan: dict) -> str | None:
    shots = shot_plan.get("shots", [])
    return shots[-1]["shot_id"] if shots else None


def compile_plans(state_pack: dict, scene_graph: dict, shot_plan: dict, motion_plan: dict,
                  fps: int, sample_rate: int = 48000) -> tuple[dict, dict]:
    duration = float(scene_graph["duration_seconds"])
    scene_id = scene_graph["scene_id"]
    sp_id = state_pack["state_pack_id"]

    edit_plan_id = f"edit_plan_{sp_id}"
    audio_cue_plan_id = f"audio_cue_plan_{sp_id}"

    beats: list[dict] = []
    cues: list[dict] = []
    beat_counter = 0
    cue_counter = 0

    def _add_beat(start: float, end: float, purpose: str, shot_id: str | None,
                  motion_ids: list[str], audio_cue_ids: list[str], rationale: str = "") -> str:
        nonlocal beat_counter
        beat_counter += 1
        bid = f"beat_{beat_counter:03d}_{purpose.split('.')[-1]}"
        beat: dict = {
            "beat_id": bid,
            "start": round(max(0.0, start), 3),
            "end":   round(min(duration, end), 3),
            "purpose": purpose,
            "motion_ids": motion_ids,
            "audio_cues": audio_cue_ids,
        }
        if shot_id:
            beat["shot_id"] = shot_id
        if rationale:
            beat["rationale"] = rationale
        beats.append(beat)
        return bid

    def _add_cue(type_: str, start: float, dur: float, gain: float, role: str = "",
                 **extra) -> str:
        nonlocal cue_counter
        cue_counter += 1
        cid = f"cue_{cue_counter:03d}_{type_.split('.')[-1]}"
        cue: dict = {
            "cue_id": cid,
            "type": type_,
            "start": round(max(0.0, start), 3),
            "duration": round(min(duration - start, dur), 3),
            "gain": float(gain),
        }
        if role:
            cue["semantic_role"] = role
        cue.update(extra)
        cues.append(cue)
        return cid

    fs = _first_shot(shot_plan)
    ls = _last_shot(shot_plan)
    is_growth = bool(_motion_ids_by_type(motion_plan, "motion.growth_reveal"))
    is_orbit  = bool(_motion_ids_by_type(motion_plan, "motion.orbit_showcase"))
    is_unfold = bool(_motion_ids_by_type(motion_plan, "motion.unfold_reveal"))
    is_flash  = bool(_motion_ids_by_type(motion_plan, "effect.lightning_flash"))
    is_pulse  = bool(_motion_ids_by_type(motion_plan, "effect.light_pulse"))
    has_castle = _has(scene_graph, "floating_castle_001")
    has_storm  = _has(scene_graph, "storm_clouds_001")
    has_base   = _has(scene_graph, "research_base_001")
    has_rover  = _has(scene_graph, "rover_001")
    has_monolith = _has(scene_graph, "monolith_001")

    ambience_role = "atmosphere"
    if has_base:
        ambience_role = "underwater_ambience"
    elif has_storm or has_castle:
        ambience_role = "storm_ambience"
    elif has_rover:
        ambience_role = "engine_ambience"

    ambience_freq = 110.0 if has_base else (90.0 if has_storm else 120.0)
    ambience_cue = _add_cue("audio.low_tone", 0.0, duration, 0.10, ambience_role,
                            frequency_hz=ambience_freq)

    if is_growth:
        growth_motions = _motion_ids_by_type(motion_plan, "motion.growth_reveal", "effect.energy_glow")
        gm = next((m for m in motion_plan["motions"] if m["type"] == "motion.growth_reveal"), None)
        gs = float(gm["start"]) if gm else 1.0
        ge = float(gm["end"]) if gm else min(duration - 1.0, 8.0)

        reveal_cue = _add_cue("audio.rise_tone", gs, max(0.5, ge - gs), 0.18, "growth_swell",
                              frequency_hz=160.0, frequency_end_hz=420.0)
        _add_beat(0.0, max(0.5, gs), "edit.establish", fs, [], [ambience_cue],
                  "set the scene before growth begins")
        _add_beat(gs, ge, "edit.action_peak", fs, growth_motions, [ambience_cue, reveal_cue],
                  "growth swells and crystals/greenhouse take shape")
        _add_beat(ge, duration, "edit.hold", ls or fs, [], [ambience_cue],
                  "hold on the fully grown form")

    elif is_unfold:
        um = next((m for m in motion_plan["motions"] if m["type"] == "motion.unfold_reveal"), None)
        us = float(um["start"]) if um else 2.0
        ue = float(um["end"]) if um else min(duration - 1.0, 6.0)
        rotate_motions = _motion_ids_by_type(motion_plan, "motion.rotate_display")
        unfold_motions = _motion_ids_by_type(motion_plan, "motion.unfold_reveal")
        deploy_cue = _add_cue("audio.pulse_tone", us, max(0.5, ue - us), 0.20, "panel_deploy",
                              frequency_hz=300.0, pulse_hz=3.0)
        _add_beat(0.0, us, "edit.establish", fs, rotate_motions, [ambience_cue],
                  "station rotates in view")
        _add_beat(us, ue, "edit.action_peak", fs, rotate_motions + unfold_motions, [ambience_cue, deploy_cue],
                  "solar panels unfold")
        _add_beat(ue, duration, "edit.hold", ls or fs, rotate_motions, [ambience_cue],
                  "hold with deployed panels")

    elif is_flash:
        flash_m = next((m for m in motion_plan["motions"] if m["type"] == "effect.lightning_flash"), None)
        fs_t = float(flash_m["start"]) if flash_m else 2.0
        fe_t = float(flash_m["end"]) if flash_m else min(duration - 2.0, 10.0)
        flash_count = int((flash_m.get("params", {}) or {}).get("flash_count", 4))
        flash_motions = [flash_m["motion_id"]] if flash_m else []
        cloud_motions = _motion_ids_by_type(motion_plan, "effect.cloud_drift")
        castle_motions = _motion_ids_by_type(motion_plan, "motion.float_drift")

        thunder_cue_ids = []
        if flash_count > 0:
            step = max(0.4, (fe_t - fs_t) / flash_count)
            for i in range(flash_count):
                t = fs_t + i * step + 0.2
                tid = _add_cue("audio.noise_burst", t, 0.35, 0.55, "lightning_impact")
                thunder_cue_ids.append(tid)

        _add_beat(0.0, fs_t, "edit.establish", fs, castle_motions + cloud_motions, [ambience_cue],
                  "establish floating castle above the storm")
        _add_beat(fs_t, fe_t, "edit.action_peak", (ls or fs), flash_motions + cloud_motions + castle_motions,
                  [ambience_cue] + thunder_cue_ids,
                  "lightning strikes synced to thunder hits")
        _add_beat(fe_t, duration, "edit.hold", (ls or fs), castle_motions + cloud_motions, [ambience_cue],
                  "hold after the flash")

    elif is_pulse and has_base:
        pulse_m = next((m for m in motion_plan["motions"] if m["type"] == "effect.light_pulse"), None)
        sub_orbit = _motion_ids_by_type(motion_plan, "motion.orbit_showcase")
        pulse_freq = float((pulse_m.get("params", {}) or {}).get("frequency_hz", 0.8)) if pulse_m else 0.8
        pulse_cue = _add_cue("audio.pulse_tone", 0.0, duration, 0.18, "base_pulse",
                             frequency_hz=220.0, pulse_hz=pulse_freq)
        _add_beat(0.0, duration * 0.33, "edit.establish", fs, sub_orbit + [pulse_m["motion_id"]] if pulse_m else sub_orbit,
                  [ambience_cue, pulse_cue], "underwater base with circling subs")
        _add_beat(duration * 0.33, duration * 0.75, "edit.action_peak", fs,
                  sub_orbit + ([pulse_m["motion_id"]] if pulse_m else []),
                  [ambience_cue, pulse_cue], "lights pulse rhythmically as subs orbit")
        _add_beat(duration * 0.75, duration, "edit.hold", ls or fs, sub_orbit,
                  [ambience_cue, pulse_cue], "hold on the base")

    elif has_rover and has_monolith:
        orbit_motions = _motion_ids_by_type(motion_plan, "motion.orbit_showcase")
        dust_motions  = _motion_ids_by_type(motion_plan, "effect.dust_trail")
        engine_cue = _add_cue("audio.pulse_tone", 0.0, duration, 0.16, "engine_pulse",
                              frequency_hz=180.0, pulse_hz=2.0)
        _add_beat(0.0, duration * 0.3, "edit.establish", fs, orbit_motions + dust_motions,
                  [ambience_cue, engine_cue], "establish rover + monolith with drone overhead")
        _add_beat(duration * 0.3, duration * 0.75, "edit.action_peak", fs, orbit_motions + dust_motions,
                  [ambience_cue, engine_cue], "rover drives past monolith, drones orbit")
        _add_beat(duration * 0.75, duration, "edit.hold", ls or fs, orbit_motions,
                  [ambience_cue], "hold on the relationship")

    else:
        _add_beat(0.0, duration, "edit.hold", fs, [m["motion_id"] for m in motion_plan.get("motions", [])],
                  [ambience_cue], "single ambient beat")

    edit_plan = {
        "edit_plan_id": edit_plan_id,
        "scene_id": scene_id,
        "source_shot_plan_id": shot_plan["shot_plan_id"],
        "source_motion_plan_id": motion_plan["motion_plan_id"],
        "audio_cue_plan_id": audio_cue_plan_id,
        "duration_seconds": duration,
        "fps": fps,
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "beats": beats,
    }
    audio_cue_plan = {
        "audio_cue_plan_id": audio_cue_plan_id,
        "scene_id": scene_id,
        "duration_seconds": duration,
        "sample_rate": sample_rate,
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cues": cues,
    }
    return edit_plan, audio_cue_plan


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("state_pack_json")
    ap.add_argument("--out-edit")
    ap.add_argument("--out-audio")
    args = ap.parse_args()

    state_pack = json.loads(Path(args.state_pack_json).read_text(encoding="utf-8"))
    files = state_pack["files"]
    scene_graph = json.loads((REPO_ROOT / files["scene_graph"]).read_text(encoding="utf-8"))
    render_plan = json.loads((REPO_ROOT / files["render_plan"]).read_text(encoding="utf-8"))
    fps = int(render_plan["fps"])

    example_dir = (REPO_ROOT / files["scene_graph"]).parent
    sp_id = state_pack["state_pack_id"]

    shot_plan_path = REPO_ROOT / "outputs" / "manifests" / f"shot_plan_{sp_id}.json"
    if not shot_plan_path.exists():
        raise SystemExit(f"[edit] missing shot plan: {shot_plan_path.relative_to(REPO_ROOT)}")
    shot_plan = json.loads(shot_plan_path.read_text(encoding="utf-8"))

    motion_plan_path = example_dir / "motion_plan.json"
    if not motion_plan_path.exists():
        raise SystemExit(f"[edit] missing motion plan: {motion_plan_path.relative_to(REPO_ROOT)}")
    motion_plan = json.loads(motion_plan_path.read_text(encoding="utf-8"))

    edit_plan, audio_cue_plan = compile_plans(state_pack, scene_graph, shot_plan, motion_plan, fps)

    edit_out  = Path(args.out_edit).resolve()  if args.out_edit  else (example_dir / "edit_plan.json")
    audio_out = Path(args.out_audio).resolve() if args.out_audio else (example_dir / "audio_cue_plan.json")
    edit_out.write_text(json.dumps(edit_plan, indent=2) + "\n", encoding="utf-8")
    audio_out.write_text(json.dumps(audio_cue_plan, indent=2) + "\n", encoding="utf-8")

    print(f"[edit] {edit_plan['edit_plan_id']}: {len(edit_plan['beats'])} beat(s) -> {edit_out.relative_to(REPO_ROOT)}")
    print(f"[edit] {audio_cue_plan['audio_cue_plan_id']}: {len(audio_cue_plan['cues'])} cue(s) -> {audio_out.relative_to(REPO_ROOT)}")
    for b in edit_plan["beats"]:
        shot = b.get("shot_id", "—")
        print(f"  {b['beat_id']:<28} {b['purpose']:<22} t={b['start']:>5.2f}..{b['end']:<5.2f}  shot={shot}  motions={len(b.get('motion_ids', []))}  cues={len(b.get('audio_cues', []))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
