"""
Edit QA — verify the edit plan + audio cue plan + (optional) assembled MP4
together form a coherent timed artifact.

Checks (subset of the spec):
  - duration_match: edit_plan.duration == render_plan duration (scene_graph)
  - audio_duration_match: audio_cue_plan.duration == edit_plan.duration
  - all_shots_resolve: every beat.shot_id is in shot_plan.shots
  - all_motions_resolve: every motion_id in beat is in motion_plan.motions
  - all_cues_resolve: every cue_id in beat is in audio_cue_plan.cues
  - no_illegal_beats: start < end and end <= duration
  - no_negative_gain
  - cues_in_bounds
  - file_audio_present (when audio MP4 path is provided)
  - file_audio_stream_present (probes via ffmpeg)

Usage:
    python tools/edit_qa_report.py <example_dir> [--check-assembled]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))


def _find_ffmpeg() -> str | None:
    env = os.environ.get("SEMVID_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return shutil.which("ffmpeg")


def _add(checks: list[dict], name: str, ok: bool, *, detail: str = "", err_class: str | None = None) -> bool:
    e = {"check": name, "status": "pass" if ok else "fail"}
    if detail:
        e["detail"] = detail
    if not ok and err_class:
        e["error_class"] = err_class
    checks.append(e)
    return ok


def run(example_dir: Path, check_assembled: bool) -> dict:
    edit_plan      = json.loads((example_dir / "edit_plan.json").read_text(encoding="utf-8"))
    audio_cue_plan = json.loads((example_dir / "audio_cue_plan.json").read_text(encoding="utf-8"))
    motion_plan    = json.loads((example_dir / "motion_plan.json").read_text(encoding="utf-8"))
    scene_graph    = json.loads((example_dir / "scene_graph.json").read_text(encoding="utf-8"))
    render_plan    = json.loads((example_dir / "render_plan.json").read_text(encoding="utf-8"))
    shot_plan_path = REPO_ROOT / "outputs" / "manifests" / f"{edit_plan['source_shot_plan_id']}.json"
    shot_plan = json.loads(shot_plan_path.read_text(encoding="utf-8"))

    checks: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []

    duration = float(scene_graph["duration_seconds"])
    _add(checks, "duration_match",
         abs(edit_plan["duration_seconds"] - duration) < 1e-3,
         detail=f"edit={edit_plan['duration_seconds']} scene={duration}",
         err_class="DURATION_MISMATCH")
    _add(checks, "audio_duration_match",
         abs(audio_cue_plan["duration_seconds"] - edit_plan["duration_seconds"]) < 1e-3,
         detail=f"audio={audio_cue_plan['duration_seconds']} edit={edit_plan['duration_seconds']}",
         err_class="DURATION_MISMATCH")
    _add(checks, "fps_match",
         int(edit_plan["fps"]) == int(render_plan["fps"]),
         detail=f"edit_fps={edit_plan['fps']} render_fps={render_plan['fps']}")

    shot_ids = {s["shot_id"] for s in shot_plan.get("shots", [])}
    motion_ids = {m["motion_id"] for m in motion_plan.get("motions", [])}
    cue_ids = {c["cue_id"] for c in audio_cue_plan.get("cues", [])}
    for b in edit_plan["beats"]:
        if b.get("shot_id"):
            _add(checks, f"shot_resolves[{b['beat_id']}]", b["shot_id"] in shot_ids,
                 detail=b["shot_id"], err_class="SHOT_MISSING")
        for mid in b.get("motion_ids", []) or []:
            _add(checks, f"motion_resolves[{b['beat_id']}:{mid}]", mid in motion_ids,
                 detail=mid, err_class="MOTION_MISSING")
        for cid in b.get("audio_cues", []) or []:
            _add(checks, f"cue_resolves[{b['beat_id']}:{cid}]", cid in cue_ids,
                 detail=cid, err_class="CUE_MISSING")
        _add(checks, f"beat_well_formed[{b['beat_id']}]",
             b["end"] > b["start"] and b["end"] <= duration + 1e-3,
             detail=f"{b['start']}..{b['end']}", err_class="ILLEGAL_BEAT")

    for c in audio_cue_plan["cues"]:
        _add(checks, f"cue_in_bounds[{c['cue_id']}]",
             c["start"] >= 0 and (c["start"] + c["duration"]) <= duration + 1e-3,
             detail=f"{c['start']}+{c['duration']}", err_class="CUE_OUT_OF_BOUNDS")
        _add(checks, f"cue_non_negative_gain[{c['cue_id']}]", c["gain"] >= 0,
             detail=str(c["gain"]), err_class="BAD_GAIN")

    audio_enabled = False
    if check_assembled:
        sp_id = edit_plan["scene_id"].rsplit("_scene", 1)[0]
        wav = REPO_ROOT / "outputs" / "audio" / f"{sp_id}_audio.wav"
        mp4_av = REPO_ROOT / "outputs" / "videos" / f"{sp_id}_av.mp4"
        _add(checks, "audio_wav_present", wav.exists(),
             detail=str(wav.relative_to(REPO_ROOT)) if wav.exists() else f"missing {wav.name}",
             err_class="FILE_MISSING")
        _add(checks, "audio_video_mp4_present", mp4_av.exists(),
             detail=str(mp4_av.relative_to(REPO_ROOT)) if mp4_av.exists() else f"missing {mp4_av.name}",
             err_class="FILE_MISSING")
        if mp4_av.exists():
            ff = _find_ffmpeg()
            if ff:
                proc = subprocess.run([ff, "-hide_banner", "-i", str(mp4_av)], capture_output=True, text=True)
                txt = (proc.stdout + proc.stderr).lower()
                has_audio = "audio:" in txt or "aac" in txt
                audio_enabled = has_audio
                _add(checks, "audio_stream_present", has_audio,
                     detail="ffprobe-equivalent inspection", err_class="AUDIO_MISSING")

    for e in checks:
        if e["status"] == "fail":
            errors.append(f"{e['check']}: {e.get('detail', '')}")

    return {
        "scene_id": scene_graph["scene_id"],
        "edit_plan_id": edit_plan["edit_plan_id"],
        "audio_cue_plan_id": audio_cue_plan["audio_cue_plan_id"],
        "status": "fail" if errors else "pass",
        "duration_seconds": duration,
        "audio_enabled": audio_enabled,
        "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("example_dir")
    ap.add_argument("--check-assembled", action="store_true")
    ap.add_argument("--out")
    args = ap.parse_args()

    example_dir = Path(args.example_dir).resolve()
    report = run(example_dir, args.check_assembled)
    sp_id = report["scene_id"].rsplit("_scene", 1)[0]
    out = Path(args.out).resolve() if args.out else \
          (REPO_ROOT / "outputs" / "edit_reports" / f"{sp_id}_edit_qa.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"[edit-qa] {report['scene_id']}: status={report['status']} checks={len(report['checks'])} "
          f"errors={len(report['errors'])} audio_enabled={report['audio_enabled']} -> {out.relative_to(REPO_ROOT)}")
    for e in report["errors"][:5]:
        print(f"  ! {e}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
