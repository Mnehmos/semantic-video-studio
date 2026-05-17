"""
Compile a ScriptPlan + NarrationPlan + CaptionPlan for a scene from its
EditPlan.

Rule-based per scene family: each beat gets a short line that names what's
happening on screen. The text is short (so a single TTS render fits inside
the beat) and the caption layout is `bottom_safe` 2-line by default. Lines
are deduplicated against a hand-tuned per-scene mapping; if a beat has no
mapping, a generic line is emitted.

Outputs (alongside the example dir):
  - script_plan.json
  - narration_plan.json
  - caption_plan.json

Usage:
    python tools/compile_script_plan.py <state_pack.json>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from env_loader import load_env_local  # noqa: E402


def _slug_from_sp(state_pack_id: str) -> str:
    return state_pack_id


# Per-scene line library, keyed by the scene's stem (the part after state_pack_).
# Each entry is a list of (beat_purpose, text). The compiler matches each edit
# beat to the first line that has the same beat_purpose and hasn't been used yet.
SCENE_LINES: dict[str, list[tuple[str, str]]] = {
    "001_rover_monolith_drones": [
        ("edit.establish",    "A small rover crosses the violet desert as two drones circle overhead."),
        ("edit.action_peak",  "The rover advances toward the black monolith while the drones keep their orbit."),
        ("edit.hold",         "Engine and monolith silhouettes settle into the alien dusk."),
    ],
    "002_crystal_forest": [
        ("edit.establish",    "Under a cold alien moon, a stand of dark crystals waits."),
        ("edit.action_peak",  "The crystal forest swells from seeds into shimmering spires."),
        ("edit.hold",         "Light pulses across the grown lattice as the moon holds."),
    ],
    "003_orbital_station": [
        ("edit.establish",    "A small orbital station turns above a red planet."),
        ("edit.action_peak",  "Solar panels unfold in sequence, reaching out to catch the sun."),
        ("edit.hold",         "The station holds its slow rotation with panels deployed."),
    ],
    "004_underwater_research_base": [
        ("edit.establish",    "An underwater research base glows on the ocean floor."),
        ("edit.action_peak",  "The base lights pulse rhythmically as two submersibles circle the dome."),
        ("edit.hold",         "The pulse continues; the subs trace their orbit."),
    ],
    "005_floating_castle_storm": [
        ("edit.establish",    "A floating castle drifts above heavy storm clouds."),
        ("edit.action_peak",  "Lightning strikes through the storm, thunder marking every flash."),
        ("edit.hold",         "Thunder fades; the castle holds above the receding storm."),
    ],
}


def _estimate_speech_duration(text: str) -> float:
    """Cheap heuristic: ~13 chars/sec of speech for narration."""
    return max(1.5, round(len(text) / 13.0 + 0.3, 2))


def compile_plans(state_pack: dict, edit_plan: dict, default_voice: str, model: str) -> tuple[dict, dict, dict]:
    sp_id = _slug_from_sp(state_pack["state_pack_id"])
    scene_stem = sp_id[len("state_pack_"):] if sp_id.startswith("state_pack_") else sp_id
    duration = float(edit_plan["duration_seconds"])

    library = SCENE_LINES.get(scene_stem, [
        ("edit.establish",   "The scene establishes."),
        ("edit.action_peak", "The key action plays out."),
        ("edit.hold",        "The scene holds."),
    ])

    used_indices: set[int] = set()
    script_lines: list[dict] = []
    line_counter = 0

    for beat in edit_plan["beats"]:
        purpose = beat["purpose"]
        match = None
        for i, (b_purpose, text) in enumerate(library):
            if i in used_indices:
                continue
            if b_purpose == purpose:
                match = i
                break
        if match is None:
            for i, (b_purpose, text) in enumerate(library):
                if i in used_indices:
                    continue
                match = i
                break
        if match is None:
            continue
        used_indices.add(match)
        _, text = library[match]
        line_counter += 1
        script_lines.append({
            "line_id": f"line_{line_counter:03d}",
            "beat_id": beat["beat_id"],
            "text": text,
            "start_offset_seconds": 0.25,
            "narration": {"enabled": True, "voice": default_voice, "emphasis": "neutral"},
            "caption":   {"enabled": True, "position": "bottom_safe", "max_lines": 2},
        })

    script_plan = {
        "script_plan_id": f"script_plan_{sp_id}",
        "scene_id": edit_plan["scene_id"],
        "source_edit_plan_id": edit_plan["edit_plan_id"],
        "duration_seconds": duration,
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "lines": script_lines,
    }

    beat_by_id = {b["beat_id"]: b for b in edit_plan["beats"]}
    narration_lines: list[dict] = []
    caption_items: list[dict] = []
    cap_counter = 0
    for line in script_lines:
        beat = beat_by_id[line["beat_id"]]
        start = float(beat["start"]) + float(line.get("start_offset_seconds", 0.0))
        end_estimate = min(duration, start + _estimate_speech_duration(line["text"]))
        end_estimate = min(end_estimate, float(beat["end"]) - 0.05)

        narration = line.get("narration", {})
        if narration.get("enabled", True):
            narration_lines.append({
                "line_id": line["line_id"],
                "beat_id": line["beat_id"],
                "text": line["text"],
                "voice": narration.get("voice", default_voice),
                "start_seconds": round(start, 3),
                "estimated_duration_seconds": round(end_estimate - start, 3),
                "output_path": f"outputs/narration/{sp_id}_{line['line_id']}.mp3",
                "synthesized": False,
            })

        caption = line.get("caption", {})
        if caption.get("enabled", True):
            cap_counter += 1
            cap_end = min(duration, start + max(1.5, end_estimate - start + 0.4))
            cap_end = min(cap_end, float(beat["end"]))
            caption_items.append({
                "caption_id": f"cap_{cap_counter:03d}",
                "beat_id": line["beat_id"],
                "line_id": line["line_id"],
                "start": round(start, 3),
                "end":   round(cap_end, 3),
                "text":  line["text"],
                "layout": {
                    "position": caption.get("position", "bottom_safe"),
                    "max_lines": int(caption.get("max_lines", 2)),
                },
            })

    narration_plan = {
        "narration_plan_id": f"narration_plan_{sp_id}",
        "scene_id": edit_plan["scene_id"],
        "source_script_plan_id": script_plan["script_plan_id"],
        "model": model,
        "default_voice": default_voice,
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "lines": narration_lines,
    }
    caption_plan = {
        "caption_plan_id": f"caption_plan_{sp_id}",
        "scene_id": edit_plan["scene_id"],
        "source_script_plan_id": script_plan["script_plan_id"],
        "duration_seconds": duration,
        "compiled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "captions": caption_items,
    }
    return script_plan, narration_plan, caption_plan


def main() -> int:
    load_env_local()
    ap = argparse.ArgumentParser()
    ap.add_argument("state_pack_json")
    ap.add_argument("--voice", default=os.environ.get("OPENAI_TTS_VOICE", "nova"))
    ap.add_argument("--model", default=os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"))
    args = ap.parse_args()

    state_pack = json.loads(Path(args.state_pack_json).read_text(encoding="utf-8"))
    files = state_pack["files"]
    example_dir = (REPO_ROOT / files["scene_graph"]).parent
    edit_plan = json.loads((example_dir / "edit_plan.json").read_text(encoding="utf-8"))

    script, narration, caption = compile_plans(state_pack, edit_plan, args.voice, args.model)
    (example_dir / "script_plan.json").write_text(json.dumps(script, indent=2) + "\n", encoding="utf-8")
    (example_dir / "narration_plan.json").write_text(json.dumps(narration, indent=2) + "\n", encoding="utf-8")
    (example_dir / "caption_plan.json").write_text(json.dumps(caption, indent=2) + "\n", encoding="utf-8")

    print(f"[script] {script['script_plan_id']}: {len(script['lines'])} line(s)")
    print(f"[narration] {narration['narration_plan_id']}: {len(narration['lines'])} line(s) (model={narration['model']} voice={narration['default_voice']})")
    print(f"[caption] {caption['caption_plan_id']}: {len(caption['captions'])} caption(s)")
    for ln in script["lines"]:
        print(f"  {ln['line_id']:<10} beat={ln['beat_id']:<28} \"{ln['text'][:70]}{'…' if len(ln['text']) > 70 else ''}\"")
    return 0


if __name__ == "__main__":
    sys.exit(main())
